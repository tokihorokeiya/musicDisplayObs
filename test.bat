@echo off
title Run OBS Music Display Test Suite
echo ===================================================
echo Running Automated Unit ^& Integration Tests
echo ===================================================
echo.

python -m unittest discover tests -v
if %ERRORLEVEL% NEQ 0 (
    echo.
    echo [ERROR] Unit test suite failed with error code %ERRORLEVEL%.
    exit /b %ERRORLEVEL%
)

echo.
echo ===================================================
echo Running Performance Benchmark Suite
echo ===================================================
echo.

python benchmark_suite.py
if %ERRORLEVEL% NEQ 0 (
    echo.
    echo [ERROR] Benchmark suite failed with error code %ERRORLEVEL%.
    exit /b %ERRORLEVEL%
)

echo.
echo ===================================================
echo All Tests and Benchmarks Passed Successfully!
echo ===================================================
