@echo off
setlocal                                                                                & rem កំណត់ដែនអថេរក្នុងស្គ្រីប
title DigiRGCloud Setup                                                                 & rem ចំណងជើងផ្ទាំងដំឡើង
set "F=%~dp0install.ps1"                                                                & rem ផ្លូវទៅកាន់ install.ps1
if not exist "%F%" ( echo install.ps1 missing & pause & exit /b 1 )                     & rem ផ្ទៀងផ្ទាត់ឯកសារ install.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File "%F%" -SourceDir "%~dp0."           & rem ដំណើរការដំឡើងពីថតបច្ចុប្បន្ន
pause                                                                                   & rem រង់ចាំមើលលទ្ធផលមុនបិទផ្ទាំង
