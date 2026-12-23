// Package desktop does what GeoDaCat and its client need from the Windows desktop.
package desktop

import (
	"log"
	"os"
	"os/exec"
	"path/filepath"
	"syscall"

	"golang.org/x/sys/windows"
)

func findEdge() string {
	for _, variable := range []string{"ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"} {
		path := filepath.Join(os.Getenv(variable), "Microsoft", "Edge", "Application", "msedge.exe")
		if _, err := os.Stat(path); err == nil {
			return path
		}
	}
	return ""
}

// OpenWindow shows the interface in a window of its own, or in the default browser.
func OpenWindow(url string) {
	if edge := findEdge(); edge != "" {
		cmd := exec.Command(edge, "--app="+url)
		err := cmd.Start()
		if err == nil {
			cmd.Process.Release()
			return
		}
		log.Printf("could not start Edge: %v", err)
	}
	OpenWithWindows(url)
}

// OpenWithWindows does what a double-click does: opens a folder or a web address.
func OpenWithWindows(target string) {
	verb, _ := windows.UTF16PtrFromString("open")
	file, err := windows.UTF16PtrFromString(target)
	if err == nil {
		err = windows.ShellExecute(0, verb, file, nil, nil, windows.SW_SHOWNORMAL)
	}
	if err != nil {
		log.Printf("could not open %s: %v", target, err)
	}
}

// ShowError tells the user what went wrong.
func ShowError(message string) { box(message, windows.MB_OK|windows.MB_ICONERROR) }

// ShowInfo tells the user something that is not a problem.
func ShowInfo(message string) { box(message, windows.MB_OK|windows.MB_ICONINFORMATION) }

// Ask shows a question. The safe answer, No, is chosen at first.
func Ask(question string) bool {
	const yes = 6
	return box(question, windows.MB_YESNO|windows.MB_ICONWARNING|windows.MB_DEFBUTTON2) == yes
}

func box(message string, kind uint32) int32 {
	text, _ := windows.UTF16PtrFromString(message)
	title, _ := windows.UTF16PtrFromString("GeoDaCat")
	answer, _ := windows.MessageBox(0, text, title, kind|windows.MB_SETFOREGROUND|windows.MB_TOPMOST)
	return answer
}

// ExplorerCommand shows a file or folder selected in the folder it lies in. Explorer runs a program
// when it is given one, and a file server can say "folder" first and show a program afterwards. So
// only a drive or a share, which cannot be a file, is opened itself.
func ExplorerCommand(path string) string {
	const limit = 259 // Explorer takes no longer paths
	path = filepath.Clean(path)
	for len(path) > limit && filepath.Dir(path) != path {
		path = filepath.Dir(path)
	}
	if rest := path[len(filepath.VolumeName(path)):]; rest == "" || rest == `\` {
		return `explorer.exe "` + path + `"`
	}
	return `explorer.exe /select,"` + path + `"`
}

// ShowInExplorer shows where a file or folder lies.
func ShowInExplorer(path string) error {
	command := ExplorerCommand(path)
	cmd := exec.Command("explorer.exe")
	// Explorer reads its own command line and needs exactly these quotes.
	cmd.SysProcAttr = &syscall.SysProcAttr{CmdLine: command}
	if err := cmd.Start(); err != nil {
		return err
	}
	return cmd.Process.Release()
}
