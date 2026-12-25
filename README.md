# Sam's Shop

## Install the local Python environment

Open PowerShell in the project folder:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install --requirement requirements.txt
.\.venv\Scripts\python.exe -m pip check
```

## Run the local Flask application

```powershell
.\.venv\Scripts\python.exe app.py
```

Open <http://127.0.0.1:5000>. Press Ctrl+C to stop it.

## Run the functional tests

```powershell
.\.venv\Scripts\python.exe -m unittest discover -v
```

## Build, release and run the container

A build requires a clean committed Git revision:

```powershell
.\scripts\build.ps1
.\scripts\release.ps1
.\scripts\run.ps1
```

Open <http://127.0.0.1:8080>. The run script starts the previously released image ID. Stop the container with:

```powershell
docker rm -f sams-shop
```

The container uses one Gunicorn worker because sessions and carts remain in process memory. SQLite and logs are temporary legacy container state and are not embedded in the image.
