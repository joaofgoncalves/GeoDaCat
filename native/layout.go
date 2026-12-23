package main

import (
	"crypto/sha256"
	"encoding/hex"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"syscall"

	"golang.org/x/sys/windows"
)

// layout knows where the installed parts and the user's catalogue are.
type layout struct {
	app  string // holds GeoDaCat.exe, runtime, server and web
	data string
}

func findLayout() (layout, error) {
	exe, err := os.Executable()
	if err != nil {
		return layout{}, err
	}
	l := layout{app: filepath.Dir(exe), data: os.Getenv("GEODACAT_DATA_DIR")}
	if l.data == "" {
		base, err := os.UserCacheDir() // %LOCALAPPDATA%
		if err != nil {
			return layout{}, err
		}
		l.data = filepath.Join(base, "GeoDaCat")
	}
	return l, nil
}

// prepare checks the installation and makes the folder for log files.
func (l layout) prepare() error {
	if _, err := os.Stat(l.python()); err != nil {
		return fmt.Errorf("the installation is incomplete, please install GeoDaCat again (%w)", err)
	}
	return os.MkdirAll(l.logs(), 0o755)
}

func (l layout) python() string    { return filepath.Join(l.app, "runtime", "python.exe") }
func (l layout) logs() string      { return filepath.Join(l.data, "logs") }
func (l layout) stateFile() string { return filepath.Join(l.data, "server.json") }

// command runs our Python program without a window.
func (l layout) command(arguments ...string) *exec.Cmd {
	cmd := exec.Command(l.python(), append([]string{"-m", "geodacat"}, arguments...)...)
	cmd.Dir = l.data
	cmd.Env = l.environment(os.Environ())
	cmd.SysProcAttr = &syscall.SysProcAttr{CreationFlags: windows.CREATE_NO_WINDOW}
	return cmd
}

// id separates copies that use different catalogues, such as a test next to the real one.
func (l layout) id() string {
	sum := sha256.Sum256([]byte(strings.ToLower(filepath.Clean(l.data))))
	return hex.EncodeToString(sum[:4])
}

// Other GIS programs set these for every program on the computer. Their Python, GDAL
// or PROJ files do not fit ours and lead to crashes or wrong coordinates.
var foreignPrefixes = []string{"PYTHON", "GDAL_", "PROJ_", "OGR_", "CONDA", "GEODACAT_"}

// environment returns the variables for the server: the user's own, minus foreign
// settings, plus the locations of our libraries.
func (l layout) environment(inherited []string) []string {
	runtime := filepath.Join(l.app, "runtime")
	library := filepath.Join(runtime, "Library")
	path := ""
	env := make([]string, 0, len(inherited)+10)
next:
	for _, entry := range inherited {
		name, value, _ := strings.Cut(entry, "=")
		upper := strings.ToUpper(name)
		if upper == "PATH" {
			path = value
			continue
		}
		for _, prefix := range foreignPrefixes {
			if strings.HasPrefix(upper, prefix) {
				continue next
			}
		}
		env = append(env, entry)
	}
	return append(env,
		"PATH="+strings.Join([]string{runtime, filepath.Join(library, "bin"), path}, ";"),
		"GDAL_DATA="+filepath.Join(library, "share", "gdal"),
		"GDAL_DRIVER_PATH="+filepath.Join(library, "lib", "gdalplugins"),
		"PROJ_DATA="+filepath.Join(library, "share", "proj"),
		"PYTHONPATH="+filepath.Join(l.app, "server"),
		"PYTHONNOUSERSITE=1",
		"PYTHONSAFEPATH=1",          // takes no modules from the folder it happens to run in
		"PYTHONDONTWRITEBYTECODE=1", // leaves nothing behind for the uninstaller
		"PYTHONUTF8=1",
		"GEODACAT_WEB_DIR="+filepath.Join(l.app, "web"),
	)
}
