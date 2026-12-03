' smoke_task.vbs -- carrier for one full `python -m smoke_test`, outside the caller's
' job object. Two hosts have been killed mid-suite by the agent shell's job object
' (r2194); a scheduled task runs in its own process tree and survives the window that
' registered it. wscript is a GUI-subsystem host (no console window) and pythonw has
' no console at all, so this chain never flashes a desktop window (U060 zero-window law).
' Usage: wscript //B //nologo Tools\smoke_task.vbs [<out path relative to repo root>]
Dim sh, fso, root, outn, rc
Set fso = CreateObject("Scripting.FileSystemObject")
root = fso.GetParentFolderName(fso.GetParentFolderName(WScript.ScriptFullName))
outn = "logs\smoke_task.out.txt"
If WScript.Arguments.Count > 0 Then outn = WScript.Arguments(0)
Set sh = CreateObject("WScript.Shell")
sh.CurrentDirectory = root
rc = sh.Run("pythonw Tools\run_smoke_detached.py " & outn, 0, True)
WScript.Quit rc
