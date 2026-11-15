[ -f go.mod ] || go mod init example.com/app
go build -trimpath -ldflags="-s -w" -o target .