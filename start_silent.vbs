Set fso = CreateObject("Scripting.FileSystemObject")
Set WshShell = CreateObject("WScript.Shell")

appDir = fso.GetParentFolderName(WScript.ScriptFullName)
WshShell.CurrentDirectory = appDir

venvPyw = fso.BuildPath(appDir, ".venv\Scripts\pythonw.exe")
If fso.FileExists(venvPyw) Then
    pywCmd = """" & venvPyw & """"
Else
    pywCmd = "pythonw.exe"
End If

appScript = fso.BuildPath(appDir, "app.py")
WshShell.Run pywCmd & " """ & appScript & """", 0, False
