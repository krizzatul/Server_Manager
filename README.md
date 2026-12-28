# Server Manager

Panou web pentru administrarea unui server Windows, accesibil din browser (PC sau telefon). Interfața e de tip desktop: pictograme, aplicații în ferestre mobile (se pot muta, redimensiona, maximiza, minimiza în bara de sus) și widget-uri cu starea sistemului. Pozițiile ferestrelor și aplicațiile deschise se păstrează la reîncărcare.

| Secțiune | Ce face |
|---|---|
| **Panou** | CPU, RAM, rețea, disc în timp real (grafice pe ultimele 30 min), spațiu pe partiții, uptime, erorile din jurnalele System/Application din ultimele 24 h |
| **Procese** | Listă sortabilă după CPU/memorie, căutare, oprire proces |
| **Servicii** | Pornire / oprire / repornire, schimbare mod de pornire (Automat / Manual / Dezactivat), filtru „automate, dar oprite” |
| **Firewall** | Starea profilurilor, toate regulile cu port/IP/program, activare/dezactivare/ștergere, regulă nouă, jurnalizarea blocărilor |
| **Trafic și acces** | Trafic pe fiecare placă de rețea, porturile deschise și ce proces le ascultă, conexiunile active spre internet, autentificările Windows reușite/eșuate (RDP, rețea) cu IP-uri, conexiunile blocate de firewall, buton „Blochează IP”, jurnalul acțiunilor din panou |
| **Fișiere** | Navigare, descărcare, încărcare, dosar nou, redenumire, ștergere — doar în dosarele permise |
| **Site web** | Site-ul firmei (www.esurvey.ro) servit direct de pe server, cu HTTPS automat: pornire/oprire, starea certificatului și a DNS-ului, vizitatori pe zi, pagini populare, de unde vin (Google, Facebook…), telefon/calculator, **cererile de ofertă** trimise din formularul site-ului, publicarea unei versiuni noi dintr-un .zip cu revenire la versiunile anterioare |
| **ARK Server Manager** | Starea managerului ARK și a serverelor de joc (pornit/oprit, hartă, cluster, port, CPU, RAM) și deschiderea panoului ARK Manager; după o reinstalare de Windows, pune la loc ce lipsește și îl setează să pornească automat; fila „Acces din internet” îl publică fără port, prin Caddy (ex. ark.esurvey.ro); pornirea și oprirea rămân în ARK Manager, care salvează lumea corect |
| **eSurvey Dosare** | Tracker-ul firmei (dosare OCPI, programări, evidența lucrărilor și numere CP, RGI), aplicație separată pe portul 8700, cu conturi proprii: instalare și actualizare din GitHub (krizzatul/ESRV-DOSARE), repornire automată, acces din internet prin Caddy, la o adresă fără port, ex. ocpi.esurvey.ro (parolă + 2FA). Copiile de siguranță și le face singură (Administrare → Copii de siguranță) |
| **PowerShell** | Consolă PowerShell adevărată, cu drepturi depline (SYSTEM): scrii orice comandă, cu Tab, istoric și programe interactive. Se deschide după confirmarea parolei panoului; deschiderea și închiderea apar în jurnal |
| **Windows Update** | Verificarea și instalarea actualizărilor Windows din panou (toate sau selectate), ascunderea celor nedorite, istoric, repornire acum / programată / anulată, verificare zilnică și instalare automată opțională |
| **Baze de date** | **MariaDB** instalată din panou (descărcare verificată, serviciu Windows, accesibilă doar de pe server, parolă root generată și arătată o singură dată) sau conectare la o instalare existentă; pornire/oprire și stare; baze de date și utilizatori cu drepturi (complet / citire și scriere / doar citire); **explorator** de tabele cu editor SQL (implicit doar citire; datele spațiale apar ca text, ex. POINT(x y)); **backup** automat câte un fișier pe bază, cu restaurare și descărcare |
| **Securitate** | Verificarea configurației Windows (firewall, Defender, actualizări, Remote Desktop/NLA, SMBv1, Guest, politici de parole și blocare, auditare, UAC, expunerea panoului, backup) cu scor, explicații și butoane „Rezolvă”; **blocare automată** a IP-urilor care încearcă parole (Windows, Remote Desktop, panou) cu expirare și listă albă; **sesiuni active** cu închidere la distanță și **schimbarea parolei** |
| **Setări** | Numele panoului și fundalul desktopului (variante sau imagine proprie); **utilizatori** (adăugare cu cod QR pentru 2FA, ștergere, mutarea 2FA pe alt telefon); **acces** (port, de unde e permis panoul, durata sesiunii, pragurile de blocare); discurile și dosarele din Fișiere; repornirea panoului și regenerarea certificatului. Schimbările care pot da control asupra serverului cer parola panoului |
| **Backup** | Fila „Foldere”: joburi programate (oră + zile) care arhivează un folder în .zip și păstrează ultimele N arhive; „Rulează acum”; istoric. Fila „Panou și aplicații”: copia criptată a setărilor și conturilor panoului și a site-ului, ARK Manager și starea copiilor făcute de eSurvey AI Hub, eSurvey Dosare și ARK Manager. Fila „Reinstalare”: ce e pregătit pentru un Windows nou și ce a rămas de făcut după |

## Instalare

1. Copiază dosarul `ServerManager` pe server, de preferat în `C:\ServerManager`.
2. Deschide **PowerShell ca Administrator** în acel dosar și rulează:
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\instalare.ps1
   ```
   Scriptul instalează Python (dacă lipsește) și pachetele, te întreabă utilizatorul și parola, îți arată un **cod QR pentru 2FA** (scanează-l cu Google Authenticator / Microsoft Authenticator), creează un certificat HTTPS, deschide portul 8443 în firewall și setează pornirea automată la boot.
3. Deschide `https://IP-SERVER:8443`. Browserul va avertiza de certificat (e autosemnat) — alegi „Continuă”.

Alt port sau acces doar de la anumite IP-uri:
```powershell
.\instalare.ps1 -Port 9443 -PermiteDeLa "86.120.10.5,192.168.1.0/24"
```

## Windows reinstalat

1. Înainte: **Backup → Reinstalare** trebuie să fie fără puncte roșii. Fă câte o copie nouă în panou, AI Hub și eSurvey Dosare. La instalarea Windows-ului șterge doar partiția sistemului.
2. După: dublu clic pe `REINSTALARE.cmd` din `<dosarul copiilor>\Reinstalare` și scrie parola copiilor panoului. Intri cu contul și codul 2FA de dinainte.
3. **Backup → Reinstalare** arată pașii rămași: accesul din internet, AI Hub și eSurvey Dosare (instalare din panou, apoi restaurare din copia lor), ARK Manager, Ollama. Datele ARK se restaurează din fișierul `.arkbak`, direct în fereastra ARK, chiar dacă dosarul lui a rămas pe alt disc: parolele din el sunt criptate cu cheia Windows-ului vechi. Dacă a dispărut și programul, se pune la loc din copia panoului.

Proba rulează pe două calculatoare Windows Server 2025 la fiecare modificare a acestei părți (`tools/proba_reinstalare.ps1`).

## Site-ul firmei (www.esurvey.ro)

Site-ul stă în `site\www` și e servit de **Caddy**, un server web care obține și reînnoiește singur certificatul HTTPS de la Let's Encrypt.

1. După `instalare.ps1`, rulează ca Administrator:
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\instalare-site.ps1
   ```
   Descarcă Caddy, deschide porturile 80 și 443 în firewall și setează pornirea automată.
2. **Router:** redirecționează porturile TCP 80 și 443 (și UDP 443) spre IP-ul local al serverului.
3. **Registrar (DNS):** pune înregistrări **A** pentru `esurvey.ro` și `www.esurvey.ro` cu IP-ul public fix al serverului. **Nu atinge înregistrările MX** — emailul rămâne la furnizorul actual.
4. În câteva minute după ce DNS-ul s-a propagat, certificatul apare singur. Verifici în „Site web → Prezentare”.

Formularul „Cere ofertă” de pe site trimite acum cererile direct în panou („Site web → Cereri de ofertă”), fără servicii externe. Paginile se pot edita direct din „Fișiere” (butonul *Editează* la fișierele .html/.css), iar o versiune nouă completă se publică din „Site web → Publicare” ca arhivă .zip.

## Adresă publică cu certificat real (ex: panou.esurvey.ro)

În **Setări → Acces și securitate → Adresă publică** scrii domeniul (ex: `panou.esurvey.ro`) și apeși **Activează**. Condiții: domeniul indică spre IP-ul public al serverului și **porturile 80 și 443** sunt redirecționate în router spre server (Let's Encrypt verifică domeniul prin 80). Panoul se deschide apoi fără port; adresa cu portul 8443 duce la cea nouă și rămâne utilă în birou, după IP. Restricțiile „Permis de la” și „Acces doar din anumite țări” se aplică și pe adresele fără port. Panoul instalează Caddy dacă lipsește, obține certificatul și trece în spatele lui; dacă nu reușește în 2 minute, revine singur.

## Acces din internet — recomandare

Panoul poate opri servicii, șterge fișiere și modifica firewall-ul, deci **nu-l expune direct pe internet dacă poți evita**. Variante, de la cea mai sigură:

1. **Tailscale** (recomandat, gratuit pentru uz personal): instalezi Tailscale pe server și pe telefon/laptop. Accesezi panoul la `https://nume-server:8443` de oriunde, fără să deschizi porturi în router. Apoi rulezi instalarea cu `-PermiteDeLa "100.64.0.0/10"` ca panoul să răspundă doar prin Tailscale.
2. **Cloudflare Tunnel** cu Cloudflare Access (ai nevoie de un domeniu, ex. `server.esurvey.ro`): tunelul face HTTPS cu certificat valid. În `data\config.json` pui `"host": "127.0.0.1"` și `"tls": false`.
3. **Port forwarding** 8443 din router spre server: merge, protejat de parolă + 2FA + blocare după 5 încercări greșite, dar e cea mai expusă variantă. Dacă ai IP fix acasă/la birou, folosește `-PermiteDeLa` cu acel IP.

## Publicarea unei versiuni (pentru Claude)

Pe GitHub rulează doar testele pe Windows, o dată, la PR. Înainte de PR, rulează local: `node --check` pe `static/js/*.js` și `static/login.js`, `python -m pyflakes app tests tools design configurare.py`, `python -m bandit -q -r app -lll -iii`, `python -m pytest -q` și `python tools/test_interfata.py`. Pe `main` ajunge exact commit-ul testat (`git merge --ff-only`).

După ce versiunea a ajuns pe `main`, rulează `python tools/amprenta.py` în clona în care a fost scrisă și **dă codul utilizatorului în conversație**: fără el, panoul nu instalează versiunea. Codul nu se scrie pe GitHub (nici în CHANGELOG, commit, PR sau issue), altfel nu mai dovedește nimic. Aceeași unealtă merge pentru eSurvey AI Hub și eSurvey Dosare: `python tools/amprenta.py arhiva.zip` sau rulată cu altă referință git din depozitul lor.

## Securitate inclusă

- Parolă (minim 12 caractere, stocată cu scrypt) **+ cod 2FA** obligatoriu; un cod nu poate fi refolosit.
- Blocare IP 15 minute după 5 încercări greșite; blocare a contului 30 de minute după 10 încercări greșite din orice IP.
- **Parola se cere din nou** (o dată la 30 de minute, pe sesiune și adresă) la acțiunile care pot da control asupra serverului: utilizatori, conturi Windows, actualizări, acces din internet, restaurări, chei API, PowerShell.
- Fișiere nu scrie în dosarele de sistem Windows și nu citește dosare cu parole sau chei; aceleași reguli se aplică la copiile de umbră, partajări și backup.
- **Codul versiunii:** actualizarea cere un cod primit în afara GitHub, deci un cont GitHub compromis nu ajunge ca să se instaleze ceva pe server.
- După login vezi data și IP-ul autentificării anterioare — dacă nu le recunoști, schimbă parola și închide celelalte sesiuni (Securitate → Cont și sesiuni).
- Sesiunea se închide după 60 min fără activitate reală (reîmprospătările automate nu o țin deschisă) și oricum după 12 ore; cookie HttpOnly / Secure / SameSite=Strict, protecție CSRF.
- HTTPS; regula de firewall a panoului (`ServerManager-Panel`) nu poate fi oprită din panou, iar „Blochează IP” refuză IP-ul tău curent — ca să nu te blochezi singur.
- Fiecare acțiune (login, oprire serviciu, regulă firewall, ștergere fișier…) se scrie în `data\audit.log` și apare în „Trafic și acces → Jurnal panou”.

## Configurare (`data\config.json`)

Aproape totul se poate schimba acum din aplicația **Setări**; fișierul rămâne util doar dacă panoul nu mai pornește.

| Cheie | Implicit | Ce înseamnă |
|---|---|---|
| `port` | 8443 | Portul panoului |
| `host` | `0.0.0.0` | `127.0.0.1` dacă folosești Cloudflare Tunnel |
| `tls` | true | HTTPS direct din panou |
| `file_roots` | `["C:\\", "D:\\"]` | Dosarele vizibile în tab-ul Fișiere — restrânge-le (ex. `["D:\\Lucrari"]`) |
| `session_minutes` | 60 | Durata sesiunii |
| `max_login_failures` / `lockout_minutes` | 5 / 15 | Blocarea la încercări greșite |

După modificare: `Restart-ScheduledTask`, adică `Stop-ScheduledTask ServerManager; Start-ScheduledTask ServerManager`.

## Operații uzuale

- **Utilizator nou / telefon nou pentru 2FA:** din Setări → Utilizatori. **Parolă uitată sau telefon pierdut:** `.venv\Scripts\python.exe configurare.py` direct pe server (din dosarul panoului, ca Administrator).
- **Pornire manuală, pentru test:** `.venv\Scripts\python.exe -m app.main`
- **Ventilatoare după placa video:** Hardware (iDRAC) → Răcire. Panoul schimbă doar „Fan Speed Offset”, cu `racadm` prin SSH-ul iDRAC-ului (portul 22, doar de pe server). Contul iDRAC are nevoie de rolul „Operator” sau „Administrator”. Înainte de dezinstalare sau de o oprire lungă, oprește controlul din aceeași filă, ca să revină treapta de dinainte.
- **Setările iDRAC din panou:** Hardware (iDRAC) → Alimentare și termic, prin aceeași conexiune SSH. Lista fixă de setări e în `app/idracset.py`, iar obiectele racadm permise în `app/idracssh.py`.
- **Consum:** Hardware (iDRAC) → Consum. Puterea vine din iDRAC, o dată pe minut (`data/perf`, 90 de zile), iar totalurile pe zile rămân în `data/energy.json`. Se adună doar minutele măsurate.
- **Dezinstalare:** `powershell -ExecutionPolicy Bypass -File .\dezinstalare.ps1`

## Structură

```
app\main.py      rutele web (API)
app\routes\      rutele API, câte un modul pe subiect (app\main.py doar pornește și leagă totul)
app\auth.py      login, 2FA, sesiuni, audit
app\monitor.py   colectare CPU/RAM/rețea/disc/procese
app\winops.py    servicii, firewall, evenimente de logon (prin PowerShell)
app\files.py     manager de fișiere
app\backup.py    joburi de backup + planificator
app\website.py   site web: Caddy, statistici, publicare, cereri de ofertă
app\companion.py aplicațiile firmei de lângă panou (instalare, supraveghere, acces din internet); app\dosare.py = eSurvey Dosare; app\arkpublic.py = ARK Manager din internet; app\webguard.py = restricțiile panoului pe portul 443
site\www\        fișierele site-ului
caddy\           serverul web, configurația și jurnalele de acces (se creează la instalare)
static\          interfața (HTML/CSS; codul e în static\js, câte un fișier pe aplicație)
data\            configurare, utilizatori, jurnal, joburi (se creează la instalare)
```
