@echo off
REM Push to master AND deploy: GitHub builds the images, the droplet pulls them.
REM With nothing new to commit it deploys whatever is already on master.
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
    git commit -m "%msg%"
) else (
    echo Nothing new to commit - adding an empty commit.
    git commit --allow-empty -m "Deploy"
)
if errorlevel 1 goto failed

echo Pushing to origin...
git push origin master
if errorlevel 1 goto failed

echo.
echo Pushed. GitHub is now building and deploying. Watch it here:
echo     https://github.com/bryan-oginga/angabacredit/actions
pause
exit /b 0

:failed
echo.
echo FAILED - nothing was pushed. Read the error above.
pause
exit /b 1
