package main

import (
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"syscall"

	"golang.org/x/sys/windows"
)

const folderMode = 0o755

var foreignHere []string

func userDataFolder() (string, error) { return os.UserCacheDir() } // %LOCALAPPDATA%

// sameName tells paths apart as Windows does.
func sameName(path string) string { return strings.ToLower(path) }

func setApart(cmd *exec.Cmd) {
	cmd.SysProcAttr = &syscall.SysProcAttr{CreationFlags: windows.CREATE_NO_WINDOW}
}

func (l layout) python() string { return filepath.Join(l.app, "runtime", "python.exe") }

func (l layout) libraries(path string) []string {
	runtime := filepath.Join(l.app, "runtime")
	library := filepath.Join(runtime, "Library")
	return []string{
		"PATH=" + strings.Join([]string{runtime, filepath.Join(library, "bin"), path}, ";"),
		"GDAL_DATA=" + filepath.Join(library, "share", "gdal"),
		"GDAL_DRIVER_PATH=" + filepath.Join(library, "lib", "gdalplugins"),
		"PROJ_DATA=" + filepath.Join(library, "share", "proj"),
	}
}
