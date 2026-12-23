//go:build windows

package window

import (
	"net/url"
	"testing"
)

func TestOnlyOurOwnAddressIsHome(t *testing.T) {
	home, _ := url.Parse("http://127.0.0.1:8737/")
	v := &view{home: home}
	for address, want := range map[string]bool{
		"http://127.0.0.1:8737/?q=roads":      true,
		"http://127.0.0.1:8737/api/x":         true,
		blank:                                 true,
		"http://127.0.0.1:8738/":              false,
		"https://127.0.0.1:8737/":             false,
		"http://127.0.0.1:8737.example.org/":  false,
		"http://127.0.0.1:8737@example.org/":  false,
		"https://example.org/127.0.0.1:8737/": false,
		"file:///C:/Windows/":                 false,
		"javascript:alert(1)":                 false,
		"":                                    false,
	} {
		if v.isHome(address) != want {
			t.Errorf("%q: %v", address, !want)
		}
	}
}
