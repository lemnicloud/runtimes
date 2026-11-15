// This command runs as UID 1000 against the existing data directory. Credentials
// arrive on stdin, not command arguments, and arbitrary hooks/output are excluded.
$app.rootCmd.addCommand(new Command({
    use: "angelcloud-rpc-superuser",
    runE: (cmd, args) => {
        try {
            if (args.length !== 0) throw new Error("Unexpected arguments");
            const raw = toString(cmd.inOrStdin(), 262145);
            if (raw.length > 262144) throw new Error("Request too large");
            const values = JSON.parse(raw);
            if (typeof values.email !== "string" || typeof values.password !== "string" ||
                values.password.length < 12 || values.password.length > 72 ||
                !/^[^\s@]+@[^\s@]+$/.test(values.email)) throw new Error("Invalid credentials");
            $app.runInTransaction((tx) => {
                const collection = tx.findCollectionByNameOrId("_superusers");
                const records = tx.findRecordsByFilter(collection, "email = {:email}", "", 1, 0, {email: values.email});
                const record = records.length ? records[0] : new Record(collection);
                record.set("email", values.email);
                record.setPassword(values.password);
                tx.save(record);
            });
            return null;
        } catch (_) {
            return new Error("Administrator could not be saved.");
        }
    }
}));
