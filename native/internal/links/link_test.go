package links

import "testing"

const uid = "0198c5b2-7d3e-7c11-9a52-3f1d2c4b5a69"

func TestLinks(t *testing.T) {
	good := map[string]string{
		"geodacat://open/PC_Home:8737/" + uid:      "pc_home:8737",
		"geodacat://open/192.168.1.20:8737/" + uid: "192.168.1.20:8737",
		"geodacat://open/pc.local/" + uid + "/":    "pc.local",
	}
	for text, host := range good {
		if got, err := parseLink(text); err != nil || got != (link{host, uid}) {
			t.Errorf("%s: %v, %v", text, got, err)
		}
	}
	for _, text := range []string{
		"", "geodacat://", "https://open/pc/" + uid, "geodacat://run/pc/" + uid,
		"geodacat://open/pc/", "geodacat://open/pc/not-an-id", "geodacat://open//" + uid,
		"geodacat://open/pc/" + uid + "/x", "geodacat://open/pc/" + uid + "?path=C:",
		"geodacat://open/user@pc/" + uid, "geodacat://open/pc%2Fevil/" + uid,
		"geodacat://open/pc:99999999/" + uid, "geodacat://open/-pc/" + uid,
		`geodacat://open/pc" --x/` + uid, "geodacat://a@open/pc/" + uid,
	} {
		if got, err := parseLink(text); err == nil {
			t.Errorf("%q was accepted as %v", text, got)
		}
	}
}

func TestOnlyNetworkPathsAreOpened(t *testing.T) {
	for path, server := range map[string]string{
		`\\NAS\GIS`:                           "NAS",
		`\\192.168.1.5\Maps\São João\a b.tif`: "192.168.1.5",
	} {
		if got, err := shareOf(path); err != nil || got != server {
			t.Errorf("%s: %q, %v", path, got, err)
		}
	}
	for _, path := range []string{
		``, `C:\Windows`, `\\NAS`, `\\NAS\`, `\\?\C:\x`, `\\.\pipe\x`, `\\NAS\a" /root,C:\b`,
		`\\NAS\a\..\b`, `\\NAS\a/b`, "\\\\NAS\\a\nb", `file://NAS/x`, `\\NAS\a:stream`, `\\NAS@80\x`,
	} {
		if got, err := shareOf(path); err == nil {
			t.Errorf("%q was accepted, server %q", path, got)
		}
	}
}
