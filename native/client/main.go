//go:build windows

package main

import (
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"time"

	"geodacat/native/internal/desktop"
	"geodacat/native/internal/links"
	"geodacat/native/internal/window"
)

func main() {
	folder, err := os.UserConfigDir() // %APPDATA%
	if err != nil {
		desktop.ShowError(err.Error())
		os.Exit(1)
	}
	known := links.LoadTrusted(filepath.Join(folder, "GeoDaCat Client"))
	if len(os.Args) < 2 {
		openCatalogue(known)
		return
	}
	if err := links.Follow(os.Args[1], known, show); err != nil {
		desktop.ShowError(err.Error())
		os.Exit(1)
	}
}

func openCatalogue(known links.Trusted) {
	if len(known.Hosts) == 0 {
		desktop.ShowInfo("GeoDaCat Client is ready.\n\nOpen the catalogue in your browser, at the address that " +
			"GeoDaCat shows under \"Use from other computers\", and click \"Open folder\" on a dataset.")
		return
	}
	address := "http://" + known.Hosts[0]
	folder, err := os.UserCacheDir() // %LOCALAPPDATA%
	if err == nil {
		folder = filepath.Join(folder, "GeoDaCat Client")
		err = os.MkdirAll(folder, 0o755)
	}
	if err == nil {
		err = window.Run(window.Options{URL: address, Folder: folder, Name: "client"})
	}
	if err != nil {
		desktop.OpenWindow(address)
	}
}

func show(path string) error {
	if err := look(path, 20*time.Second); err != nil {
		return fmt.Errorf("this computer cannot open the file. Is the folder shared with you, and is the drive on?\n\n%s", path)
	}
	return desktop.ShowInExplorer(path)
}

// look waits for a share that may be asleep, but not forever.
func look(path string, patience time.Duration) error {
	found := make(chan error, 1)
	go func() {
		_, err := os.Stat(path)
		found <- err
	}()
	select {
	case err := <-found:
		return err
	case <-time.After(patience):
		return errors.New("no answer")
	}
}
