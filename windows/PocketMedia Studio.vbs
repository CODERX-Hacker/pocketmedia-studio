Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")
appDir = fso.GetParentFolderName(WScript.ScriptFullName)
shell.CurrentDirectory = appDir

exePath = appDir & "\dist\PocketMedia Studio.exe"
pyScript = appDir & "\pocket_media_studio.py"

If fso.FileExists(exePath) Then
    shell.Run """" & exePath & """", 1, False
Else
    ' Launch via pythonw.exe (0 = hidden console, runs just like a native .exe window)
    rc = shell.Run("pythonw """ & pyScript & """", 0, False)
    If rc <> 0 Then
        shell.Run "pyw """ & pyScript & """", 0, False
    End If
End If
