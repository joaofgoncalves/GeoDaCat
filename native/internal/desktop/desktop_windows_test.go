package desktop

import (
	"strings"
	"testing"
)

func TestExplorerNeverGetsAProgramToRun(t *testing.T) {
	for path, want := range map[string]string{
		`\\NAS\GIS\maps\roads.shp`: `explorer.exe /select,"\\NAS\GIS\maps\roads.shp"`,
		`\\NAS\GIS\maps`:           `explorer.exe /select,"\\NAS\GIS\maps"`,
		`\\NAS\GIS\tool.exe`:       `explorer.exe /select,"\\NAS\GIS\tool.exe"`,
		`\\NAS\GIS`:                `explorer.exe "\\NAS\GIS"`,
		`\\NAS\GIS\`:               `explorer.exe "\\NAS\GIS\"`,
		`D:\`:                      `explorer.exe "D:\"`,
	} {
		if got := ExplorerCommand(path); strings.TrimSuffix(got, `\"`) != strings.TrimSuffix(want, `\"`) && got != want {
			t.Errorf("%s: %s", path, got)
		}
	}
	long := `\\NAS\GIS\` + strings.Repeat(`folder\`, 60) + "roads.shp"
	if got := ExplorerCommand(long); !strings.HasPrefix(got, `explorer.exe /select,"\\NAS\GIS\folder`) || len(got) > 285 {
		t.Errorf("a long path: %s", got)
	}
}
