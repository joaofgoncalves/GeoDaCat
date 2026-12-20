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

// ShowInExplorer opens the folder of a file with the file selected, or a folder itself.
func ShowInExplorer(path string, isFolder bool) error {
	const limit = 259 // Explorer takes no longer paths
	command := `explorer.exe /select,"` + path + `"`
	if isFolder || len(path) > limit {
		for folder := path; ; folder = filepath.Dir(folder) {
			if (isFolder || folder != path) && len(folder) <= limit {
				command = `explorer.exe "` + folder + `"`
				break
			}
		}
	}
	cmd := exec.Command("explorer.exe")
	// Explorer reads its own command line and needs exactly these quotes.
	cmd.SysProcAttr = &syscall.SysProcAttr{CmdLine: command}
	if err := cmd.Start(); err != nil {
		return err
	}
	return cmd.Process.Release()
}
