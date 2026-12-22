"""What keeps GDAL from asking the internet because a file says so."""

# Files saved from a web service name its address as the place of their description.
OFFLINE = {
    "GML_DOWNLOAD_SCHEMA": "NO",
    "GDAL_HTTP_TIMEOUT": "1",
    "GDAL_HTTP_PROXY": "127.0.0.1:9",  # nobody is there, whatever else a driver may try
}
