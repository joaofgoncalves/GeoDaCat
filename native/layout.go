package main

import (
	"crypto/sha256"
	"encoding/hex"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
)

// layout knows where the installed parts and the user's catalogue are.
type layout struct {
	app  string // holds the program, runtime, server and web
	data string
}

func findLayout() (layout, error) {
	exe, err := os.Executable()
	if err != nil {
		return layout{}, err
	}
	l := layout{app: filepath.Dir(exe), data: os.Getenv("GEODACAT_DATA_DIR")}
	if l.data == "" {
		base, err := userDataFolder()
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
	return os.MkdirAll(l.logs(), folderMode)
}

func (l layout) logs() string      { return filepath.Join(l.data, "logs") }
func (l layout) stateFile() string { return filepath.Join(l.data, "server.json") }

// command runs our Python program without a window.
func (l layout) command(arguments ...string) *exec.Cmd {
	cmd := exec.Command(l.python(), append([]string{"-m", "geodacat"}, arguments...)...)
	cmd.Dir = l.data
	cmd.Env = l.environment(os.Environ())
	setApart(cmd)
	return cmd
}

// id separates copies that use different catalogues, such as a test next to the real one.
func (l layout) id() string {
	sum := sha256.Sum256([]byte(sameName(filepath.Clean(l.data))))
	return hex.EncodeToString(sum[:4])
}

// Other GIS programs set these for every program on the computer. Their Python, GDAL
// or PROJ files do not fit ours and lead to crashes or wrong coordinates.
var foreignPrefixes = []string{"PYTHON", "GDAL_", "PROJ_", "OGR_", "CONDA", "GEODACAT_"}

// environment returns the variables for the server: the user's own, minus foreign
// settings, plus the locations of our libraries.
func (l layout) environment(inherited []string) []string {
	path := ""
	env := make([]string, 0, len(inherited)+16)
next:
	for _, entry := range inherited {
		name, value, _ := strings.Cut(entry, "=")
		upper := strings.ToUpper(name)
		if upper == "PATH" {
			path = value
			continue
		}
		for _, prefix := range append(foreignPrefixes, foreignHere...) {
			if strings.HasPrefix(upper, prefix) {
				continue next
			}
		}
		env = append(env, entry)
	}
	env = append(env,
		"PYTHONPATH="+filepath.Join(l.app, "server"),
		"PYTHONNOUSERSITE=1",
		"PYTHONSAFEPATH=1",          // takes no modules from the folder it happens to run in
		"PYTHONDONTWRITEBYTECODE=1", // leaves nothing behind for the uninstaller
		"PYTHONUTF8=1",
		"GEODACAT_WEB_DIR="+filepath.Join(l.app, "web"),
	)
	return append(env, l.libraries(path)...)
}
