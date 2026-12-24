@echo off
setlocal EnableDelayedExpansion
cd /d "%~dp0"
title Build Aim Coach
echo ==================================================
echo  Aim Coach - one-click build (takes 5 to 15 minutes)
echo  Makes a ready-to-share zip: the game + ALL trained models
echo ==================================================

rem ---------------------------------------------------------------- 1. look at the models first
set HAVE_MODEL=1
if not exist "models\tier_rf.joblib" set HAVE_MODEL=0
if not exist "models\improve_acc.joblib" set HAVE_MODEL=0
if not exist "models\improve_rt.joblib" set HAVE_MODEL=0
set HAVE_LAB=0
if exist "models\ai_lab\sens_advisor.joblib" set HAVE_LAB=1
if "%HAVE_MODEL%"=="1" (echo Found the game models in models\) else (echo NOTE: game models missing - they will be trained from data\dataset\sessions.csv)
if "%HAVE_LAB%"=="1" (echo Found the notebook models in models\ai_lab\) else (echo NOTE: no notebook models in models\ai_lab\ - those features use rule fallbacks)

rem ---------------------------------------------------------------- 2. pick a Python that scikit-learn 1.6.x supports (3.12 or 3.11)
rem The notebook (ai_lab) models were saved with scikit-learn 1.6.1, which has no wheels for Python 3.13/3.14.
set PY=
py -3.12 -c "pass" >nul 2>nul && set PY=py -3.12
if "%PY%"=="" py -3.11 -c "pass" >nul 2>nul && set PY=py -3.11
if "%PY%"=="" py -3.10 -c "pass" >nul 2>nul && set PY=py -3.10
if "%PY%"=="" goto :nopython
echo Using: %PY%

rem scikit-learn version must match the one that SAVED the models (pickles). Default 1.6.1 = the Colab notebook.
set SKV=1.6.1
if exist "models\SKLEARN_VERSION.txt" set /p SKV=<"models\SKLEARN_VERSION.txt"
echo Target scikit-learn: %SKV%

rem Recreate the build env if it was made with another Python (e.g. 3.14) or another scikit-learn
if exist ".build_venv\Scripts\python.exe" (
  ".build_venv\Scripts\python.exe" -c "import sys,sklearn; sys.exit(0 if sys.version_info[:2]<=(3,12) and sklearn.__version__=='%SKV%' else 1)" >nul 2>nul
  if errorlevel 1 (
    echo Old build environment does not match - recreating it...
    rmdir /s /q ".build_venv"
  )
)
if not exist ".build_venv\Scripts\python.exe" (
  echo Creating a clean build environment...
  %PY% -m venv .build_venv || goto :fail
)
call ".build_venv\Scripts\activate.bat"
python -m pip install --upgrade pip >nul 2>nul
echo Installing the tools (needs internet the first time)...
python -m pip install -r requirements.txt "scikit-learn==%SKV%" pyinstaller || goto :fail

rem ---------------------------------------------------------------- 3. make sure EVERY model loads with this scikit-learn
echo Checking the models load with scikit-learn %SKV%...
python tools\check_models.py
set CHK=%errorlevel%
if "%CHK%"=="1" goto :retrain
if "%HAVE_MODEL%"=="0" goto :retrain
goto :modelsok

:retrain
rem The game models (models\*.joblib) were saved by another scikit-learn version: retrain them here (1-3 minutes)
if not exist "data\dataset\sessions.csv" (
  echo The game models cannot be loaded and data\dataset\sessions.csv is missing, so they cannot be retrained.
  goto :fail
)
echo Retraining the game models with scikit-learn %SKV% (old ones backed up to models\_backup)...
if not exist "models\_backup" mkdir "models\_backup"
for %%f in (tier_rf.joblib improve_acc.joblib improve_rt.joblib meta.json eval_report.txt) do if exist "models\%%f" copy /y "models\%%f" "models\_backup\%%f" >nul
python tools\train_models.py data\dataset\sessions.csv --out models || goto :fail
python tools\check_models.py
set CHK=%errorlevel%
if "%CHK%"=="1" goto :modelfail
set HAVE_MODEL=1

:modelsok
if "%CHK%"=="2" (
  echo WARNING: some notebook models in models\ai_lab could not be loaded with scikit-learn %SKV%.
  echo Those features will use their rule-based fallback. Put the Colab version in models\SKLEARN_VERSION.txt to fix.
)
python tools\make_icon.py
if exist build rmdir /s /q build
if exist dist rmdir /s /q dist

rem ---------------------------------------------------------------- 4. build the game (scikit-learn and scipy INCLUDED)
echo Building the game...
pyinstaller --noconfirm --onedir --windowed --name AimCoach --icon assets\icon.ico ^
  --collect-all ursina --collect-all panda3d --collect-all panda3d_gltf --collect-all panda3d_simplepbr ^
  --collect-all sklearn --collect-all scipy --collect-all joblib --collect-all threadpoolctl ^
  --hidden-import jsonschema --hidden-import PIL ^
  --exclude-module cv2 --exclude-module pandas --exclude-module matplotlib ^
  --exclude-module imageio_ffmpeg --exclude-module imageio --exclude-module torch ^
  --add-data "drills;drills" --add-data "schema;schema" --add-data "assets;assets" run_game.py || goto :fail

rem ---------------------------------------------------------------- 5. put ALL trained models next to the exe (game + ai_lab)
echo Adding the trained models...
xcopy /e /i /y /q "models" "dist\AimCoach\models" >nul
if exist "dist\AimCoach\models\_backup" rmdir /s /q "dist\AimCoach\models\_backup"
if "%HAVE_MODEL%"=="1" if not exist "dist\AimCoach\models\tier_rf.joblib" goto :fail
if "%HAVE_LAB%"=="1" if not exist "dist\AimCoach\models\ai_lab\sens_advisor.joblib" goto :fail

rem ---------------------------------------------------------------- 6. test the finished build
echo Testing the build (a window may flash for a few seconds)...
if exist "dist\AimCoach\data\selftest.txt" del /q "dist\AimCoach\data\selftest.txt"
start /wait "" "dist\AimCoach\AimCoach.exe" --selftest
if not exist "dist\AimCoach\data\selftest.txt" goto :crashfail
findstr /c:"SELFTEST OK" "dist\AimCoach\data\selftest.txt" >nul || goto :selftestfail
if "%HAVE_MODEL%"=="1" (
  findstr /c:"coach=model" "dist\AimCoach\data\selftest.txt" >nul
  if errorlevel 1 goto :modelfail
)
if "%HAVE_LAB%"=="1" (
  findstr /c:"ai_lab=0" "dist\AimCoach\data\selftest.txt" >nul
  if not errorlevel 1 goto :labfail
)
echo Self test passed:
type "dist\AimCoach\data\selftest.txt"
rmdir /s /q "dist\AimCoach\data"
copy /y "tools\README_FOR_PLAYERS.txt" "dist\AimCoach\README.txt" >nul
if exist LICENSE copy /y LICENSE "dist\AimCoach\LICENSE.txt" >nul

rem ---------------------------------------------------------------- 7. make the zips to share
set VER=
for /f "delims=" %%v in ('python -c "from aim_coach import APP_VERSION; print(APP_VERSION)"') do set VER=%%v
set ZIPNAME=AimCoach-v%VER%-Windows.zip
set MODELZIP=AimCoach-v%VER%-models.zip
if exist "%ZIPNAME%" del /q "%ZIPNAME%"
if exist "%MODELZIP%" del /q "%MODELZIP%"
echo Making %ZIPNAME% ... (this can take a minute)
powershell -NoProfile -Command "Compress-Archive -Path 'dist\AimCoach' -DestinationPath '%ZIPNAME%' -Force" || goto :fail
echo Making %MODELZIP% (all models on their own, game + ai_lab)...
powershell -NoProfile -Command "Compress-Archive -Path 'dist\AimCoach\models\*' -DestinationPath '%MODELZIP%' -Force" || goto :fail
echo.
echo ==================================================
echo  DONE:  %ZIPNAME%
for %%f in ("%ZIPNAME%") do echo  Size: %%~zf bytes
echo  Contains: AimCoach.exe, the drills, ALL trained models (models\ and models\ai_lab\) and a README.
echo  Also:  %MODELZIP%  (the models folder alone)
echo  Give the game zip to anyone. They unzip it and double-click AimCoach.exe.
echo  No Python, no install. Windows 10 or 11.
echo ==================================================
explorer /select,"%~dp0%ZIPNAME%"
pause
exit /b 0

:nopython
echo Python 3.12 or 3.11 was not found (needed: scikit-learn %SKV% does not support Python 3.13+).
echo Install Python 3.12 from python.org, then double-click this file again.
pause
exit /b 1

:crashfail
echo.
echo The game crashed during the self test (no dist\AimCoach\data\selftest.txt was written).
echo Run dist\AimCoach\AimCoach.exe --selftest by hand to see the error and send it to the team.
pause
exit /b 1

:selftestfail
echo.
echo The build was made but its self test did not pass:
type "dist\AimCoach\data\selftest.txt"
pause
exit /b 1

:modelfail
echo.
echo The game models could not be loaded (the game would run in rules mode).
echo Details: dist\AimCoach\data\selftest.txt  /  output of tools\check_models.py above
pause
exit /b 1

:labfail
echo.
echo None of the notebook models in models\ai_lab could be loaded.
echo Fix: in Colab run  import sklearn; print(sklearn.__version__)  and write that version
echo on one line in models\SKLEARN_VERSION.txt, then run this file again.
pause
exit /b 1

:fail
echo.
echo Something went wrong (see the messages above). Send a screenshot to the team.
pause
exit /b 1
