package main

import (
	"os"
	"os/exec"
	"path/filepath"
	"syscall"
)

const folderMode = 0o700 // other people on this computer have no business in a catalogue

// Libraries of other programs must not take the place of ours, nor their settings.
var foreignHere = []string{"LD_LIBRARY_PATH", "LD_PRELOAD", "LD_AUDIT", "FONTCONFIG_", "CPL_", "HDF5_", "SSL_CERT_"}

func userDataFolder() (string, error) {
	if base := os.Getenv("XDG_DATA_HOME"); filepath.IsAbs(base) {
		return base, nil
	}
	home, err := os.UserHomeDir()
	return filepath.Join(home, ".local", "share"), err
}

func sameName(path string) string { return path }

// setApart gives the server a group of its own, so that Ctrl+C in a terminal reaches only us and
// we can end what is left of it.
func setApart(cmd *exec.Cmd) { cmd.SysProcAttr = &syscall.SysProcAttr{Setpgid: true} }

func (l layout) python() string { return filepath.Join(l.app, "runtime", "bin", "python3") }

func (l layout) libraries(path string) []string {
	runtime := filepath.Join(l.app, "runtime")
	share := filepath.Join(runtime, "share")
	if path == "" {
		path = "/usr/local/bin:/usr/bin:/bin"
	}
	return []string{
		"PATH=" + filepath.Join(runtime, "bin") + ":" + path,
		"GDAL_DATA=" + filepath.Join(share, "gdal"),
		"GDAL_DRIVER_PATH=" + filepath.Join(runtime, "lib", "gdalplugins"),
		"PROJ_DATA=" + filepath.Join(share, "proj"),
		"HDF5_PLUGIN_PATH=" + filepath.Join(runtime, "lib", "hdf5", "plugin"),
		"SSL_CERT_FILE=" + certificates(filepath.Join(runtime, "ssl", "cacert.pem")),
		"FONTCONFIG_FILE=" + filepath.Join(l.app, "fonts.conf"),
		"GEODACAT_LAUNCHER=" + program(),
	}
}

// certificates is the list of those that this computer trusts, a company's own among them. Ours,
// which comes with Python, is for systems without one.
func certificates(ours string) string {
	for _, file := range []string{
		os.Getenv("SSL_CERT_FILE"),
		"/etc/ssl/certs/ca-certificates.crt", // Debian, Ubuntu, Arch
		"/etc/pki/tls/certs/ca-bundle.crt",   // Fedora, Red Hat
		"/etc/ssl/ca-bundle.pem",             // openSUSE
	} {
		if info, err := os.Stat(file); err == nil && !info.IsDir() {
			return file
		}
	}
	return ours
}

// program is the file that starts GeoDaCat again. An AppImage runs from a place of the moment.
func program() string {
	if image := os.Getenv("APPIMAGE"); filepath.IsAbs(image) {
		return image
	}
	exe, err := os.Executable()
	if err != nil {
		return ""
	}
	return exe
}
