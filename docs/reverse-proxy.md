# Yomibako hinter einem Reverse Proxy

[← Zurück zur README](../README.md)

So erreichst du Yomibako im Heimnetz unter einem Namen wie `manga.example.com` statt unter `http://192.168.1.50:8080`. In den Beispielen ist

- `192.168.1.50` der Yomibako-Container,
- `192.168.1.20` der Proxy,
- `manga.example.com` der gewünschte Name.

## 1. Namen im Heimnetz anlegen

Trage in deinem DNS (Pi-hole, AdGuard Home, Router) ein, dass `manga.example.com` auf die **IP des Proxys** zeigt, nicht auf den Container.

Yomibako braucht einen eigenen Namen. Ein Unterpfad wie `example.com/manga/` geht nicht.

## 2. Host im Proxy anlegen

### Nginx Proxy Manager

*Hosts → Proxy Hosts → Add Proxy Host*

- **Domain Names:** `manga.example.com`
- **Scheme:** `http`, **Forward Hostname / IP:** `192.168.1.50`, **Forward Port:** `8080`
- **Cache Assets:** aus, **Websockets Support:** nicht nötig
- *SSL:* Zertifikat wählen und **Force SSL** einschalten. Ist der Name nur intern erreichbar, klappt Let's Encrypt nur per **DNS Challenge**. Ohne Zertifikat geht es auch, dann über `http://`.
- *Advanced:* damit große Uploads durchgehen

  ```nginx
  client_max_body_size 0;
  proxy_request_buffering off;
  ```

### nginx

```nginx
server {
    listen 443 ssl;
    server_name manga.example.com;
    ssl_certificate     /etc/ssl/manga.example.com/fullchain.pem;
    ssl_certificate_key /etc/ssl/manga.example.com/privkey.pem;

    client_max_body_size 0;
    proxy_request_buffering off;

    location / {
        proxy_pass http://192.168.1.50:8080;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

### Caddy

```caddy
manga.example.com {
    tls internal
    reverse_proxy 192.168.1.50:8080
}
```

`tls internal` stellt ein eigenes Zertifikat aus, dem du auf deinen Geräten einmal vertrauen musst. Hast du eine öffentliche Domain mit DNS Challenge eingerichtet, lass die Zeile weg.

### Traefik (Datei-Provider)

```yaml
http:
  routers:
    yomibako:
      rule: Host(`manga.example.com`)
      entryPoints: [websecure]
      service: yomibako
      tls: {}
  services:
    yomibako:
      loadBalancer:
        servers:
          - url: http://192.168.1.50:8080
```

## 3. Yomibako den Proxy nennen

Im Yomibako-Container, mit der IP deines Proxys:

```bash
sed -i 's/^YOMIBAKO_TRUSTED_PROXIES=.*/YOMIBAKO_TRUSTED_PROXIES=192.168.1.20/' /etc/yomibako.env && systemctl restart yomibako
```

Erst damit zählt die Login-Bremse pro Gerät statt für alle gemeinsam, und Cookies werden bei HTTPS als sicher markiert. Mehrere Adressen trennst du mit Komma, Netze wie `192.168.1.0/24` gehen auch. Trage nur Proxys ein: Wer hier steht, darf die Adresse der Besucher vorgeben.

Hast du den Schritt vergessen, zeigt dir die Verwaltung den fertigen Befehl mit der richtigen Adresse an.

## Gut zu wissen

- **Lesen geht ohne Anmeldung,** wenn du es nicht unter Verwaltung → Zugriff umstellst. Jeder, der den Proxy-Host erreicht, kann deine Mangas lesen. Gib ihn deshalb nicht ungeschützt ins Internet frei, sondern nur ins Heimnetz oder VPN, oder schalte im Proxy eine Anmeldung davor (Access List, Authelia, Authentik).
- **Der Lesestand hängt am Namen.** Browser merken sich Cookies pro Adresse. Was du vorher unter `http://192.168.1.50:8080` ohne Konto gelesen hast, erscheint unter dem neuen Namen nicht. Mit einem Konto spielt das keine Rolle.
- **Upload bricht mit „Der Reverse Proxy lässt so große Dateien nicht durch“ ab?** Dann fehlt `client_max_body_size 0;`.
