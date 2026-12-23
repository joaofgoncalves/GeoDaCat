package links

import (
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

func TestLocation(t *testing.T) {
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch {
		case strings.HasSuffix(r.URL.Path, uid):
			w.Write([]byte(`{"path": "\\\\NAS\\GIS\\a.tif"}`))
		case strings.HasSuffix(r.URL.Path, "away"):
			http.Redirect(w, r, "http://example.com/", http.StatusFound)
		default:
			w.WriteHeader(http.StatusConflict)
			w.Write([]byte(`{"detail": "It is not shared."}`))
		}
	}))
	defer server.Close()
	host := strings.TrimPrefix(server.URL, "http://")
	if path, err := locationOf(link{host, uid}); err != nil || path != `\\NAS\GIS\a.tif` {
		t.Errorf("%q, %v", path, err)
	}
	if _, err := locationOf(link{host, "other"}); err == nil || err.Error() != "It is not shared." {
		t.Errorf("the reason is lost: %v", err)
	}
	if path, err := locationOf(link{host, "away"}); err == nil {
		t.Errorf("a redirect was followed to %q", path)
	}
}

func TestOnlyThePrivateNetworkIsAsked(t *testing.T) {
	for host, near := range map[string]bool{
		"127.0.0.1:8737": true, "192.168.1.20": true, "10.0.0.5:80": true,
		"8.8.8.8": false, "8.8.8.8:8737": false, "": false,
	} {
		if isOnThisNetwork(host) != near {
			t.Errorf("%q should be near: %v", host, near)
		}
	}
	// Refused before a connection is made, so this test sends nothing.
	if _, err := locationOf(link{"8.8.8.8:8737", uid}); err != errNotHere {
		t.Errorf("a public address was not refused: %v", err)
	}
}
