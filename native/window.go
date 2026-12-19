package main

import (
	"log"
	"os"
	"os/exec"
	"path/filepath"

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

// openWindow shows the interface in a window of its own, or in the default browser.
func openWindow(url string) {
	if edge := findEdge(); edge != "" {
		cmd := exec.Command(edge, "--app="+url)
		err := cmd.Start()
		if err == nil {
			cmd.Process.Release()
			return
		}
		log.Printf("could not start Edge: %v", err)
	}
	openWithWindows(url)
}

// openWithWindows does what a double-click does: opens a folder or a web address.
func openWithWindows(target string) {
	verb, _ := windows.UTF16PtrFromString("open")
	file, err := windows.UTF16PtrFromString(target)
	if err == nil {
		err = windows.ShellExecute(0, verb, file, nil, nil, windows.SW_SHOWNORMAL)
	}
	if err != nil {
		log.Printf("could not open %s: %v", target, err)
	}
}

func showError(message string) {
	text, _ := windows.UTF16PtrFromString(message)
	title, _ := windows.UTF16PtrFromString("GeoDaCat")
	windows.MessageBox(0, text, title, windows.MB_OK|windows.MB_ICONERROR)
}
