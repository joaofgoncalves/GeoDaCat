// Package links follows what a click on "Open folder" asks for on a computer that shows the
// catalogue of another one.
package links

import (
	"fmt"

	"geodacat/native/internal/desktop"
)

// Follow asks the catalogue where a file is, and shows it. The first time the user has to agree.
func Follow(text string, known Trusted, show func(path string) error) error {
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
	return show(path)
}
