@echo off
REM Push to master WITHOUT deploying. GitHub builds the images but leaves production alone.
REM To deploy later, run push.bat. Do not rebuild on the server: that is the slow way.
setlocal
cd /d "%~dp0"

for /f %%b in ('git rev-parse --abbrev-ref HEAD') do set branch=%%b
if not "%branch%"=="master" (
    echo You are on branch "%branch%", not master. Nothing was pushed.
    pause
    exit /b 1
)

set "msg="
set /p msg="Enter commit message (blank is fine): "
if "%msg%"=="" set "msg=Update"

echo Adding all changes...
git add .
if errorlevel 1 goto failed

git diff --cached --quiet
if errorlevel 1 (
    git commit -m "%msg% [no deploy]"
) else (
    echo Nothing new to commit - adding an empty commit.
    git commit --allow-empty -m "Push without deploy [no deploy]"
)
if errorlevel 1 goto failed

echo Pushing to origin...
git push origin master
if errorlevel 1 goto failed

echo.
echo Pushed. GitHub is building the images but will NOT deploy:
echo     https://github.com/bryan-oginga/angabacredit/actions
echo To deploy later, run push.bat.
pause
exit /b 0

:failed
echo.
echo FAILED - nothing was pushed. Read the error above.
pause
exit /b 1
