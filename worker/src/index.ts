interface Env {
  API_TOKEN: string;
  MEDIA_BUCKET: R2Bucket;
}

const extensions: ReadonlyMap<string, string> = new Map([
  ["image/jpeg", "jpg"],
  ["image/png", "png"],
  ["image/heic", "heic"],
]);

export default {
  async fetch(request: Request, env: Env): Promise<Response> {
    if (!env.API_TOKEN || request.headers.get("Authorization") !== `Bearer ${env.API_TOKEN}`) {
      return new Response("Unauthorized", { status: 401 });
    }

    const { pathname } = new URL(request.url);
    const bucket = env.MEDIA_BUCKET;

    if (request.method === "POST" && pathname === "/upload") {
      const type = request.headers.get("Content-Type")?.split(";")[0].trim().toLowerCase() ?? "";
      const extension = extensions.get(type);
      if (!extension) return new Response("Unsupported image type", { status: 415 });
      if (!request.body || request.headers.get("Content-Length") === "0") {
        return new Response("Missing image body", { status: 400 });
      }

      const timestamp = new Date().toISOString().slice(0, 19).replace(/[-:]/g, "").replace("T", "_");
      const key = `${timestamp}_${crypto.randomUUID()}.${extension}`;
      // R2 requires a known-length stream. Some clients send chunked bodies.
      const length = Number(request.headers.get("Content-Length"));
      let body: ReadableStream | ArrayBuffer;
      let transfer: Promise<void> = Promise.resolve();
      if (Number.isSafeInteger(length) && length > 0) {
        const stream = new FixedLengthStream(length);
        body = stream.readable;
        transfer = request.body.pipeTo(stream.writable);
      } else {
        body = await request.arrayBuffer();
        if (!body.byteLength) return new Response("Missing image body", { status: 400 });
      }
      await Promise.all([
        bucket.put(key, body, {
          httpMetadata: { contentType: type },
          customMetadata: { status: "pending" },
        }),
        transfer,
      ]);
      return Response.json({ key }, { status: 201 });
    }

    if (request.method === "GET" && pathname === "/pending") {
      const keys: string[] = [];
      let cursor: string | undefined;
      do {
        const page = await bucket.list({ cursor, include: ["customMetadata"] } as R2ListOptions);
        for (const object of page.objects) {
          if (object.customMetadata?.status === "pending") keys.push(object.key);
        }
        cursor = page.truncated ? page.cursor : undefined;
      } while (cursor);
      return Response.json(keys, { headers: { "Cache-Control": "no-store" } });
    }

    const match = /^\/(file|ack)\/([^/]+)$/.exec(pathname);
    if (match) {
      let key: string;
      try {
        key = decodeURIComponent(match[2]);
      } catch {
        return new Response("Invalid key", { status: 400 });
      }
      if (match[1] === "file" && request.method === "GET") {
        const object = await bucket.get(key);
        if (!object) return new Response("Not found", { status: 404 });
        const headers = new Headers({ "Cache-Control": "no-store", "Content-Length": String(object.size) });
        object.writeHttpMetadata(headers);
        return new Response(object.body, { headers });
      }
      if (match[1] === "ack" && request.method === "POST") {
        await bucket.delete(key);
        return new Response(null, { status: 204 });
      }
    }
    return new Response("Not found", { status: 404 });
  },
} satisfies ExportedHandler<Env>;
