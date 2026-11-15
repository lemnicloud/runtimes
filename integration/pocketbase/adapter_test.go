package integration

import (
	"ganigeorgiev.com/pocketbase/pocketbase"
	"ganigeorgiev.com/pocketbase/pocketbase/core"
	"ganigeorgiev.com/pocketbase/pocketbase/plugins/jsvm"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

// Exercise the exact shipped JS adapter against two app instances sharing one
// SQLite database, including updating an account while the first app is active.
func TestPocketBaseRPCAdapterSharedDatabase(t *testing.T) {
	dir := t.TempDir()
	hooks, err := filepath.Abs("../../catalog/pocketbase/rootfs/usr/local/share/angelcloud/pocketbase/hooks")
	if err != nil {
		t.Fatal(err)
	}
	app := pocketbase.NewWithConfig(pocketbase.Config{DefaultDataDir: dir})
	if err = app.Bootstrap(); err != nil {
		t.Fatal(err)
	}
	defer app.ClearBootstrap()
	call := func(password string) {
		t.Helper()
		other := pocketbase.NewWithConfig(pocketbase.Config{DefaultDataDir: dir})
		jsvm.MustRegister(other, jsvm.Config{HooksDir: hooks})
		other.RootCmd.SetArgs([]string{"angelcloud-rpc-superuser"})
		other.RootCmd.SetIn(strings.NewReader(`{"email":"owner@example.com","password":"` + password + `"}`))
		if err := other.Execute(); err != nil {
			t.Fatal(err)
		}
	}
	call("long_test_password_one")
	found, err := app.FindFirstRecordByData(core.CollectionNameSuperusers, "email", "owner@example.com")
	if err != nil || !found.ValidatePassword("long_test_password_one") {
		t.Fatal("create failed", err)
	}
	call("long_test_password_two")
	found, err = app.FindFirstRecordByData(core.CollectionNameSuperusers, "email", "owner@example.com")
	if err != nil || !found.ValidatePassword("long_test_password_two") {
		t.Fatal("update failed", err)
	}
	if _, err = os.Stat(filepath.Join(dir, "data.db")); err != nil {
		t.Fatal(err)
	}
}
