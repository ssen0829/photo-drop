Option Explicit
Dim shell, fs, folder, script, quote
Set shell = CreateObject("WScript.Shell")
Set fs = CreateObject("Scripting.FileSystemObject")
folder = fs.GetParentFolderName(WScript.ScriptFullName)
script = fs.BuildPath(folder, "server.py")
quote = Chr(34)
shell.CurrentDirectory = folder
shell.Run "pythonw.exe " & quote & script & quote, 0, False
