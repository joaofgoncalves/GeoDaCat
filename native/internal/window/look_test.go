//go:build windows

package window

import (
	"os"
	"path/filepath"
	"testing"
)

func TestTheWindowComesBackWhereItWas(t *testing.T) {
	path := filepath.Join(t.TempDir(), "window.json")
	kept := look{Left: -1900, Top: 40, Right: -500, Bottom: 900, Maximised: true,
		Back: colour{0x1b, 0x25, 0x30}, Text: colour{0xff, 0xff, 0xff}, Ground: colour{1, 2, 3}}
	kept.write(path)
	if read := readLook(path); read != kept {
		t.Errorf("read %+v", read)
	}
}

func TestADamagedPlaceIsForgotten(t *testing.T) {
	path := filepath.Join(t.TempDir(), "window.json")
	for _, content := range []string{"", "{", `{"left":"x"}`, `{"left":5,"back":"red"}`} {
		os.WriteFile(path, []byte(content), 0o644)
		if read := readLook(path); read != firstLook {
			t.Errorf("%q gave %+v", content, read)
		}
	}
	if readLook(path + ".none").hasPlace() {
		t.Error("there is a place without a file")
	}
}

func TestColours(t *testing.T) {
	var c colour
	if err := c.UnmarshalText([]byte("#1b2530")); err != nil || c != (colour{0x1b, 0x25, 0x30}) {
		t.Errorf("%v, %v", c, err)
	}
	for _, wrong := range []string{"", "#12", "#1234567", "1b2530#", "#zz0000"} {
		if c.UnmarshalText([]byte(wrong)) == nil {
			t.Errorf("%q was taken for a colour", wrong)
		}
	}
	if !c.isDark() || firstLook.Back.isDark() {
		t.Error("dark and light are mixed up")
	}
	if half := (colour{0, 0, 0}).towards(colour{200, 100, 50}, 50); half != (colour{100, 50, 25}) {
		t.Errorf("mixed to %v", half)
	}
}
