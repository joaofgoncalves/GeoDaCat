package main

import (
	"slices"
	"strings"
	"testing"
)

func TestEnvironmentDropsSettingsOfOtherGISPrograms(t *testing.T) {
	l := layout{app: `C:\Olá Mundo\GeoDaCat`, data: `C:\data`}
	env := l.environment([]string{
		`Path=C:\Windows`, `PROJ_LIB=C:\OSGeo4W\share\proj`, `gdal_data=C:\old`,
		`PYTHONHOME=C:\Python`, `USERPROFILE=C:\Users\x`,
	})
	if !slices.Contains(env, `USERPROFILE=C:\Users\x`) {
		t.Error("a normal variable was lost")
	}
	if !slices.Contains(env, `PATH=C:\Olá Mundo\GeoDaCat\runtime;C:\Olá Mundo\GeoDaCat\runtime\Library\bin;C:\Windows`) {
		t.Errorf("wrong PATH in %v", env)
	}
	for _, entry := range env {
		if strings.Contains(entry, "OSGeo4W") || strings.Contains(entry, `C:\old`) || strings.Contains(entry, `C:\Python`) {
			t.Errorf("foreign setting kept: %s", entry)
		}
	}
}

func TestIDDependsOnTheCatalogueOnly(t *testing.T) {
	a := layout{app: `C:\a`, data: `C:\Data\GeoDaCat`}.id()
	if a != (layout{app: `C:\b`, data: `c:\data\geodacat\`}).id() {
		t.Error("the same folder gave different ids")
	}
	if a == (layout{data: `C:\other`}).id() {
		t.Error("different folders gave the same id")
	}
}
