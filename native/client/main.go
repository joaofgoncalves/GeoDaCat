package main

import (
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"time"

	"geodacat/native/internal/desktop"
	"geodacat/native/internal/window"
)

func main() {
	folder, err := os.UserConfigDir() // %APPDATA%
	if err != nil {
		desktop.ShowError(err.Error())
		os.Exit(1)
	}
	known := loadTrusted(filepath.Join(folder, "GeoDaCat Client"))
	if len(os.Args) < 2 {
		openCatalogue(known)
		return
	}
	if err := follow(os.Args[1], known); err != nil {
		desktop.ShowError(err.Error())
		os.Exit(1)
	}
}

func openCatalogue(known trusted) {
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

// follow does what a click on "Open folder" in the catalogue asks for.
func follow(text string, known trusted) error {
	target, err := parseLink(text)
	if err != nil {
		return err
	}
	if !known.has(target.host) {
		if !isOnThisNetwork(target.host) {
			return fmt.Errorf("%s was not found on your network, so the link was not followed", target.host)
		}
		question := fmt.Sprintf("Open folders from the GeoDaCat catalogue on this computer?\n\n%s\n\n"+
			"Answer Yes only if you know it. You will not be asked again for it.", target.host)
		if !desktop.Ask(question) {
			return nil
		}
	}
	if err := known.add(target.host); err != nil {
		desktop.ShowError("The answer could not be saved: " + err.Error())
	}
	path, err := locationOf(target)
	if err != nil {
		return err
	}
	server, err := shareOf(path)
	if err != nil {
		return err
	}
	// Windows signs in to every server it is sent to, so it is sent to near ones only.
	if !isOnThisNetwork(server) {
		return fmt.Errorf("%s is not on your network, so it was not opened:\n%s", server, path)
	}
	info, err := look(path, 20*time.Second)
	if err != nil {
		return fmt.Errorf("this computer cannot open the file. Is the folder shared with you, and is the drive on?\n\n%s", path)
	}
	return desktop.ShowInExplorer(path, info.IsDir())
}

// look waits for a share that may be asleep, but not forever.
func look(path string, patience time.Duration) (os.FileInfo, error) {
	type answer struct {
		info os.FileInfo
		err  error
	}
	found := make(chan answer, 1)
	go func() {
		info, err := os.Stat(path)
		found <- answer{info, err}
	}()
	select {
	case a := <-found:
		return a.info, a.err
	case <-time.After(patience):
		return nil, errors.New("no answer")
	}
}
