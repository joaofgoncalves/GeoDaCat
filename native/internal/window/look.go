//go:build windows

package window

import (
	"encoding/json"
	"fmt"
	"log"
	"os"
)

// colour is written like "#1b2530", as the page does.
type colour struct{ r, g, b byte }

func (c colour) MarshalText() ([]byte, error) {
	return fmt.Appendf(nil, "#%02x%02x%02x", c.r, c.g, c.b), nil
}

func (c *colour) UnmarshalText(text []byte) error {
	var read colour
	if n, err := fmt.Sscanf(string(text), "#%02x%02x%02x", &read.r, &read.g, &read.b); n != 3 || len(text) != 7 {
		return fmt.Errorf("%q is not a colour: %v", text, err)
	}
	*c = read
	return nil
}

func (c colour) ref() uint32 { return uint32(c.r) | uint32(c.g)<<8 | uint32(c.b)<<16 }

func (c colour) isDark() bool { return 299*int(c.r)+587*int(c.g)+114*int(c.b) < 128_000 }

// towards mixes a share of another colour in, given in percent.
func (c colour) towards(other colour, percent int) colour {
	mix := func(a, b byte) byte { return byte((int(a)*(100-percent) + int(b)*percent) / 100) }
	return colour{mix(c.r, other.r), mix(c.g, other.g), mix(c.b, other.b)}
}

// look is kept, so that the window comes back where it was and in its colours.
type look struct {
	Left      int32  `json:"left"`
	Top       int32  `json:"top"`
	Right     int32  `json:"right"`
	Bottom    int32  `json:"bottom"`
	Maximised bool   `json:"maximised"`
	Back      colour `json:"back"`
	Text      colour `json:"text"`
	Ground    colour `json:"ground"`
}

var firstLook = look{
	Back:   colour{0xff, 0xff, 0xff},
	Text:   colour{0x1b, 0x25, 0x30},
	Ground: colour{0xee, 0xf1, 0xf4},
}

func (l look) hasPlace() bool { return l.Right-l.Left >= 200 && l.Bottom-l.Top >= 150 }

func readLook(path string) look {
	read := firstLook
	content, err := os.ReadFile(path)
	if err != nil {
		return firstLook
	}
	if err := json.Unmarshal(content, &read); err != nil {
		log.Printf("the place of the window was not understood: %v", err)
		return firstLook
	}
	return read
}

func (l look) write(path string) {
	content, err := json.Marshal(l)
	if err == nil {
		err = os.WriteFile(path, content, 0o644)
	}
	if err != nil {
		log.Printf("the place of the window was not saved: %v", err)
	}
}
