@echo off
setlocal
call "C:\Program Files\Microsoft Visual Studio\18\Community\VC\Auxiliary\Build\vcvars64.bat" >nul || exit /b 1
set "QT=%CD%\.build\6.7.1\msvc2019_64"
cl /nologo /std:c++20 /Zc:__cplusplus /permissive- /MD /O2 /EHsc /LD /utf-8 /DUNICODE /D_UNICODE /DNOMINMAX /I"%QT%\include" /I"%QT%\include\QtCore" /I"%QT%\include\QtGui" /I"%QT%\include\QtWidgets" /I".build\modorganizer-uibase-2.5.2\src" /I".build\modorganizer-uibase-2.5.2\src\game_features" /Fo.build\ nif_bridge.cpp /link /LIBPATH:"%QT%\lib" Qt6Core.lib Qt6Widgets.lib Qt6Gui.lib /OUT:dds_plus\nif_bridge.dll /IMPLIB:.build\nif_bridge.lib
