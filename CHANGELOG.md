# Noutăți Server Manager

## 1.74.0 — nu mai poți rămâne din greșeală fără acces la panou
- Cât e activă adresa publică, panoul verifică serverul web (Caddy) la 20 de secunde și îl repornește singur dacă s-a oprit sau nu mai răspunde. Dacă nu pornește nici după mai multe încercări, panoul revine pe portul lui (ex. 8443) și te anunță.
- Nu se mai poate crea sau porni o regulă de firewall care blochează porturile panoului pentru toată lumea sau pentru adresa ta.
- Sarcina și procesele panoului, serverul web și serviciile de care depind rețeaua și firewall-ul nu mai pot fi oprite din Procese, Servicii și Sarcini programate.
- Din afara rețelei, panoul refuză oprirea serverului și dezactivarea adresei publice. Repornirea merge în continuare.
- „Panou doar din rețeaua locală” nu mai apare ca recomandare cât e activă adresa publică.

## 1.73.1 — „Verifică din nou” arată că lucrează
- Cât se verifică, butonul scrie „Se verifică…”, iar la final apare rezultatul și ora cu secunde. Înainte, dacă nu se schimba nimic, părea că butonul nu merge.
- În „Porturi deschise spre internet” fiecare port are butonul „Doar rețeaua locală”, fără să mai mergi în Firewall. Porturile panoului și ale site-ului nu îl au.
- Dacă un port e deschis de mai multe reguli, se vede câte mai sunt.

## 1.73.0 — restrângerea porturilor și din afara biroului
- Poți restrânge la rețeaua locală porturile de care panoul nu are nevoie (de exemplu WinRM sau Network Discovery) și când ești conectat din internet. Înainte, panoul refuza orice restrângere din afară.
- La Remote Desktop apare întâi un avertisment: din afara rețelei nu va mai merge, dar panoul rămâne accesibil.
- Regulile care deschid și porturile panoului sau ale site-ului se pot restrânge în continuare doar din rețeaua locală.

## 1.72.0 — alertele se deosebesc prin culoare, după gravitate
- Pe Discord sunt acum șase culori: 🔴 critic, 🟠 avertizare, 🟡 de știut (rezolvat singur), 🔵 informativ, 🟢 rezolvat, ⚪ obișnuit.
- „Atacator blocat” e galben, iar conectarea la panou de pe un IP cunoscut e gri. Conectarea de pe un IP nou rămâne portocalie.
- AI Hub, Dosare și Ollama oprite vin pe roșu, ca ARK Manager și site-ul.
- Același semn colorat apare în subiectul emailurilor și în istoricul alertelor din Setări.

## 1.71.0 — verificarea „Copii de siguranță” vede toate copiile
- Securitate → Verificare sistem arată câte un rând pentru fiecare copie: setările panoului, AI Hub, Dosare, ARK Manager, lumile ARK, bazele de date și joburile din Backup. Vezi ultima copie reușită, unde e salvată și ce e de rezolvat.
- Punctul roșu nu mai apare doar pentru că nu ai joburi în Backup. Apare dacă o copie e oprită, nu a reușit niciodată sau stă pe discul Windows-ului.

## 1.70.2 — încă o alarmă falsă la „Porturi deschise spre internet”
- Regula Windows „WFD Driver-only” e valabilă doar pentru Wi-Fi Direct, nu pentru rețeaua obișnuită. Verificarea nu o mai ia drept regulă care deschide porturile serverului.

## 1.70.1 — fără alarmă falsă la „Porturi deschise spre internet”
- Verificarea sistemului credea că regulile Windows făcute doar pentru propriile componente (de exemplu „Windows Feature Experience Pack”) deschid toate porturile serverului. Acum le ia în seamă numai pentru programele din acele componente.
- Lista arată astfel regula care deschide cu adevărat fiecare port.

## 1.70.0 — blocarea în firewall și pentru AI Hub și Dosare
- Blocarea automată numără acum și autentificările greșite din AI Hub și Dosare, adunate cu cele din panou și din Windows. Cine trece de prag e blocat în firewall, pe toate porturile.
- Motivul arată unde s-a încercat, de exemplu „5 autentificări eșuate în 15 min (AI Hub 3, Dosare 2)”. La fel și în lista „Sub observație”.
- Sub „Ultima verificare” vezi de unde se citesc încercările și dacă un jurnal nu se poate citi.
- După „Deblochează”, adresa nu mai e blocată la loc un minut mai târziu din cauza greșelilor vechi.
- Reparat: la a doua deschidere a secțiunii „Blocare automată”, setările apăreau goale, iar „Salvează” ar fi oprit blocarea.

## 1.69.1 — fără fereastra codului, dacă e oprit
- Dacă ai debifat cererea codului versiunii, fereastra pentru cod nu mai apare deloc: nici la AI Hub și Dosare, nici la Server Manager. Rămâne doar confirmarea.
- Fiecare aplicație are bifa ei: AI Hub și Dosare în „Mai multe”, Server Manager în Setări → Actualizări.

## 1.69.0 — actualizare mai simplă la AI Hub și Dosare
- Actualizarea eSurvey AI Hub și eSurvey Dosare arată acum ca la Server Manager: versiunea instalată, dacă e una nouă, ce aduce ea și un singur buton, „Actualizează acum”.
- Cât se instalează, se vede doar pasul curent, fără jurnal. La final apare „Ultima actualizare”, cu versiunile și ora.
- Reinstalarea, cererea codului versiunii și jurnalul instalării sunt în „Mai multe”.

## 1.68.0 — codul versiunii la eSurvey Dosare
- **eSurvey Dosare** se instalează și se actualizează doar cu codul versiunii, primit în conversația lui, la fel ca eSurvey AI Hub. Fără cod nu se descarcă nimic.
- Cererea se poate opri din fereastra eSurvey Dosare, cu parola panoului.

## 1.67.0 — codul versiunii la AI Hub, alt model pentru scanări
- **eSurvey AI Hub** se instalează și se actualizează doar cu codul versiunii, primit în conversația lui. Fără cod nu se descarcă nimic. Cererea se poate opri din fereastra Hub-ului, cu parola panoului.
- Dacă un cod nu se potrivește, mesajul spune pentru ce versiune trebuie cerut codul.
- **Modelul recomandat pentru scanări** e acum `qwen3-vl:8b-instruct`. Cel vechi, `qwen3-vl:8b`, raționa întâi și uneori întorcea pagina goală. Dacă îl ai deja, rămâne pe server până îl ștergi tu.

## 1.66.0 — codul versiunii, la actualizare
- De la versiunea următoare, panoul se actualizează doar cu **codul versiunii**, pe care îl primești în conversația cu Claude. Codul dovedește că fișierele descărcate sunt chiar cele pregătite: dacă cineva ar intra în contul GitHub, nu ar putea instala nimic pe server.
- Codul nu apare pe GitHub. Dacă nu se potrivește, nu se instalează nimic.
- Se poate da și la actualizarea eSurvey AI Hub și eSurvey Dosare; acolo e opțional, până când conversațiile lor vor da și ele codul.
- Cererea codului se poate opri din Setări → Actualizări, cu parola panoului.

## 1.65.0 — securitate: serverul web, autentificarea și reparațiile mici
- **Serverul web (Caddy) se actualizează din panou**: Site web → Prezentare → „Actualizează”. Versiunea nouă, 2.11.9, repară mai multe probleme de securitate. Site-ul și adresele publice se întrerup câteva secunde; dacă versiunea nouă nu pornește, revine singură cea veche.
- După actualizare, comenzile spre serverul web le mai pot da doar panoul și administratorii, iar panoul recunoaște cererile care vin cu adevărat de la el.
- **Autentificare**: cine îți știe numele de utilizator nu te mai poate ține afară. Blocarea contului nu se aplică în rețeaua locală și pe adresele de pe care ai mai intrat în ultimele 60 de zile; blocarea pe adresă rămâne.
- Dacă adresa ta de internet se schimbă în timpul lucrului, panoul cere parola o dată. O sesiune copiată pe alt calculator, din altă rețea, nu mai merge.
- Încercările de parolă trimise în paralel nu mai pot depăși limita.
- MariaDB nu se instalează dacă suma de control nu e publicată.
- Dacă Windows nu poate cripta o parolă, panoul nu o mai salvează în clar, ci spune că nu a salvat.
- Jurnalul se împarte în fișiere de 5 MB și se păstrează ultimele șase.
- Programele Windows folosite de panou se pornesc cu calea completă.

## 1.64.0 — securitate: o sesiune deschisă nu mai e de ajuns
- **Parola panoului la acțiunile care pot da control asupra serverului**: utilizatori noi, conturi Windows, actualizări, acces din internet, restaurări, chei API, dosarele permise în Fișiere, formatarea și ștergerea partițiilor, ștergerea copiilor de umbră, iDRAC și destinația alertelor. Se cere o dată la 30 de minute, numai pentru sesiunea și adresa ta. Fără cod 2FA.
- **Copii de umbră**: restaurarea respectă regulile din Fișiere. Datele panoului, ale aplicațiilor, certificatele și conturile Windows nu mai pot fi scoase din copii.
- **Fișiere**: nu se mai scrie în Windows, Program Files, ProgramData, AppData, dosarul ARK Manager sau direct în rădăcina discului C:. În dosarele serverelor ARK se scrie după confirmarea parolei.
- Cheile certificatelor, conturile Windows și datele ARK Manager nu se mai pot citi, partaja sau pune într-un backup obișnuit.
- **iDRAC și email**: dacă schimbi adresa serverului, parola se scrie din nou. Cea salvată nu mai pleacă la altă adresă.
- **Firewall, servicii, sarcini**: se acceptă doar nume exacte. Un „*” sau alte majuscule nu mai ocolesc protecția regulilor panoului.
- Parolele greșite la schimbarea parolei și la mutarea 2FA se numără ca la autentificare; după cinci, sesiunea se închide.

## 1.63.0 — PowerShell în panou
- Aplicația „Comenzi” e acum **PowerShell**: o consolă adevărată, în care scrii orice comandă. Merg Tab, săgețile pentru istoric, culorile, Ctrl+C și programele interactive.
- Meniul „Comenzi utile” scrie comanda în consolă; o pornești tu, cu Enter.
- Consola are drepturi depline pe server, deci se deschide doar după ce confirmi parola panoului (fără cod 2FA). Confirmarea ține 30 de minute de la ultima tastă, doar pentru sesiunea și adresa de la care ai dat-o.
- Deschiderea, închiderea și parolele greșite apar în jurnal. O consolă nefolosită 30 de minute se închide singură.

## 1.62.0 — consumul serverului, în kWh și lei
- Hardware (iDRAC) → filă nouă, **Consum**: puterea acum, azi, luna aceasta și estimarea pentru o lună; grafic al puterii pe 24 de ore, 7, 30 sau 90 de zile; consumul pe zile și pe luni, cu partea plăcii video separat.
- Pui prețul pe kWh și panoul arată și costul în lei.
- Coloana „În repaus” arată cât consumă serverul când nu lucrează, ca să compari înainte și după o schimbare.
- Folosește măsurătorile adunate deja în ultimele 90 de zile. Totalurile pe zile se păstrează de acum fără limită și intră în copia setărilor.

## 1.61.3 — setările de alimentare se pot schimba
- Reparat: „iDRAC nu oferă această setare” la politica de redundanță și la celelalte setări de alimentare. iDRAC răspunde altfel când e întrebat de o singură setare, iar panoul nu recunoștea formatul și nu mai trimitea schimbarea.
- Dacă iDRAC răspunde cu ceva neașteptat, textul lui apare sub setare.

## 1.61.2 — motivul pentru care o setare iDRAC nu se schimbă
- Dacă iDRAC refuză sau nu reține o setare, răspunsul lui complet rămâne scris sub ea (înainte dispărea după câteva secunde) și ajunge în jurnal.
- Politica de redundanță: panoul așteaptă mai mult confirmarea și, dacă e nevoie, încearcă și al doilea nume al setării din iDRAC.
- Panoul verifică și la sfârșit că iDRAC nu a revenit singur la valoarea veche.

## 1.61.1 — cât duce fiecare sursă
- Fila „Alimentare și termic” arată curentul și puterea aproximativă ale fiecărei surse, plus dacă una e în repaus (Hot Spare) și starea redundanței. iDRAC 8 nu le dădea pe calea folosită până acum, de aceea coloanele erau goale.

## 1.61.0 — setările de alimentare și termice din iDRAC, în panou
- Hardware (iDRAC) → filă nouă, **Alimentare și termic**: politica de redundanță, Hot Spare, sursa principală, corecția factorului de putere, limita de consum, profilul termic, limita aerului evacuat, turația suplimentară și turația minimă.
- Fiecare schimbare e citită înapoi din iDRAC: panoul spune „reușit” doar dacă iDRAC arată valoarea nouă. Schimbările apar în jurnal.
- Protecții: setările surselor nu se schimbă dacă o sursă are probleme; limita de consum se acceptă doar în intervalul recomandat de iDRAC; turația suplimentară nu se poate schimba de mână cât e reglată automat.
- Panoul trimite prin SSH doar citiri și scrieri pentru o listă fixă de setări, cu valori numerice.

## 1.60.1 — ventilatoarele coboară sigur după liniște
- Reparat: la anumite intervale între citirile temperaturii, controlul automat nu mai cobora turația niciodată.
- Fila „Răcire” arată în câte minute urmează coborârea, turația medie a ventilatoarelor și consumul serverului.

## 1.60.0 — ventilatoarele după temperatura plăcii video
- Hardware (iDRAC) → filă nouă, **Răcire**: panoul citește temperatura plăcii video și reglează singur „Fan Speed Offset” din iDRAC. Sub 60 °C fără turație suplimentară, de la 60 °C Low, de la 70 °C Medium, de la 78 °C High. Pragurile se pot schimba.
- Urcă imediat și coboară doar după 5 minute de liniște. Dacă placa nu mai poate fi citită, ventilatoarele trec cel puțin pe Medium. La oprirea controlului revine treapta de dinainte.
- E oprit până îl pornești tu. Contul iDRAC folosit de panou are nevoie de rolul „Operator” sau „Administrator”; panoul trimite doar două comenzi fixe, iar cheia SSH a iDRAC-ului se confirmă la pornire.
- Alertă nouă: „Ventilatoare: control automat”, dacă iDRAC refuză comenzile mai mult de 2 minute.

## 1.59.0 — comenzi Windows din panou
- Aplicație nouă, Sistem → **Comenzi**: rulează direct din panou comenzi care doar citesc informații (powercfg, systeminfo, ipconfig, netstat, ping, tracert, nvidia-smi și altele), cu buton de copiere a rezultatului.
- Lista e fixă: din browser nu se pot trimite comenzi scrise liber. Fiecare rulare apare în jurnalul de audit.

## 1.58.3 — culorile paginii de autentificare
- Pagina de autentificare e albastru-închis, cu butonul albastru, după modelul ales de IGM. Aceeași foaie de stil merge în toate cele patru aplicații.

## 1.58.2 — stilul autentificării, același în toate aplicațiile
- Foaia de stil comună se potrivește fără modificări și în celelalte trei aplicații, iar câmpul „Cod 2FA” arată peste tot ca celelalte câmpuri. În panou nu se vede nicio schimbare.

## 1.58.1 — autentificarea pe o singură pagină
- Utilizatorul, parola și codul 2FA se cer din nou împreună, pe aceeași pagină, iar mesajul de eroare nu spune care e greșit. Cine ghicește parola nu mai află că e bună. Aspectul nou rămâne.
- Jurnalul de audit arată când parola a fost corectă, dar codul greșit.

## 1.58.0 — autentificare nouă, în doi pași
- Pagina de autentificare are stilul pictogramelor și va fi aceeași în toate cele patru aplicații: doar pictograma, numele și câmpurile.
- Codul 2FA se cere pe un al doilea ecran, după ce utilizatorul și parola sunt bune. Rămâne obligatoriu.
- Jurnalul de audit arată separat când cineva a scris parola corectă, dar nu și codul 2FA.
- Pagina nu mai folosește fundalul ales pentru desktop; numele ales pentru panou rămâne.

## 1.57.1 — pictograma eSurvey AI Hub
- eSurvey AI Hub are ca pictogramă un creier electronic, în stilul celorlalte aplicații.

## 1.57.0 — pictograme în același stil
- Server Manager are pictogramă nouă, în stilul celorlalte aplicații: negru lucios, ramă roșie, metal periat. Apare în browser, pe desktop, pe telefon și la autentificare.
- ARK Manager, eSurvey Dosare și AI Hub sunt redesenate cu aceeași ramă și aceeași lumină. Aplicația eSurvey AI Hub din panou folosește pictograma Hub-ului.
- Fișierele pentru toate cele patru aplicații sunt în `design/pictograme`.

## 1.56.2 — „Deschide în tab nou” merge și din afara biroului
- eSurvey AI Hub și eSurvey Dosare: din birou, butonul deschide adresa locală, ca până acum; din afară, adresa publică (ex. https://ai.esurvey.ro).

## 1.56.1 — aplicația AI se numește eSurvey AI Hub
- Aplicația „AI” se numește acum **eSurvey AI Hub**. Se deschide direct la Hub, primul în listă; Ollama, Modele, Acces din rețea și Stocare sunt dedesubt.
- Setări → Acces: textul de sub „Alte domenii pentru panou” nu mai e înghesuit în stânga.

## 1.56.0 — panoul fără port; restricțiile se aplică și pe 443
- Server Manager se deschide din internet la adresa fără port (ex. https://panou.esurvey.ro). Adresa cu `:8443` duce la cea nouă. După IP, din birou, rămâne `:8443`.
- **Reparat (din 1.55.0):** „Acces doar din anumite țări” și „Permis de la” apărau doar portul 8443. eSurvey Dosare și AI Hub, mutate pe 443, rămăseseră în afara lor, doar cu parolă și cod 2FA. Restricțiile se aplică acum și la adresele fără port, inclusiv la panou. Site-ul firmei rămâne deschis tuturor.
- Dacă restricțiile nu pot fi citite, aplicațiile rămân doar pe adresa cu portul 8443, apărată de firewall.
- Pentru ARK Manager, restricția pe țări se aplică dacă adaugi portul lui (3737) în Firewall → Blocare pe țări → Porturi.

## 1.55.0 — eSurvey Dosare și AI Hub din internet, fără port
- eSurvey Dosare și eSurvey AI Hub se deschid din internet la adrese fără port (ex. https://ocpi.esurvey.ro, https://ai.esurvey.ro). Se schimbă singure la actualizarea panoului, cu aceleași certificate; în router nu e nimic de făcut.
- Adresele vechi, cu `:8443`, duc la cele noi, deci semnele de carte merg în continuare. Filele deja deschise pe ele merg până la închidere.
- Panoul rămâne pe portul 8443.

## 1.54.0 — ARK Manager din internet, fără port
- Aplicații → ARK → **Acces din internet**: ARK Manager se deschide la un nume al lui (ex. ark.esurvey.ro), fără port, cu certificat Let's Encrypt, prin serverul web al panoului. Cere ARK Manager d96713e sau mai nou, care vede adresa reală a vizitatorului în spatele serverului web.
- Legătura dintre serverul web și ARK Manager verifică certificatul acestuia. Dacă o restaurare aduce alt `ca.crt` sau alt port, regula se actualizează singură în cel mult un minut.
- Fereastra arată conturile ARK fără cod 2FA. Adresa intră în alerta de expirare a certificatelor și în pașii de după o reinstalare.
- „Deschide în tab nou” folosește adresa publică atunci când panoul e deschis pe un nume public.
- Panoul consideră datele ARK criptate de alt Windows doar dacă toate cheile sunt refuzate de trei ori și DPAPI funcționează. O eroare trecătoare nu mai poate duce la cererea unei restaurări.

## 1.53.1 — ARK Manager cu parole criptate, după o reinstalare
- ARK Manager criptează de la versiunea 8db65a7 parolele și codurile 2FA cu cheia Windows-ului. După o reinstalare, dosarul lui de pe alt disc rămâne, dar secretele nu se mai pot citi. Panoul recunoaște acum situația, nu mai pornește managerul așa și îți cere copia `.arkbak`, în fereastra ARK.

## 1.53.0 — ARK Manager își face singur copia
- Copia panoului nu mai cuprinde conturile și setările ARK Manager: și le salvează el, criptat (Panel settings → Backup). În copia panoului rămâne programul, ca să poată fi pus la loc pe un Windows nou.
- Nou: dacă ARK Manager e la loc, dar fără date, fereastra ARK le restaurează direct din fișierul `.arkbak`, cu parola copiei. Backup → Reinstalare arată pasul acesta.
- Backup avertizează dacă ARK Manager nu are copia pornită sau are o versiune care nu și-o face.
- Copiile mai vechi ale panoului, care conțin și datele ARK, se pot restaura în continuare.

## 1.52.0 — starea copiei proprii a ARK Manager
- Backup → „Panou și aplicații” arată și copia pe care și-o face ARK Manager (de la versiunea 932df42): programul, dosarul, ultima copie și eroarea. Intră și în alertele de backup eșuat sau ratat.
- Conturile și setările ARK rămân și în copia panoului, până e probată pe server copia proprie.
- Backup → Reinstalare arată serverul ARK cu cel mai vechi „ultim backup” al lumii.

## 1.51.2 — ARK: DirectX se instalează și când programul Microsoft eșuează
- „Pregătește și pornește” se oprea la „DirectX: instalarea a ieșit cu codul 4294967287”. Acum, dacă programul de instalare Microsoft eșuează, panoul scoate din același pachet semnat fișierele cerute de serverele ARK și merge mai departe. Motivul eșecului, din jurnalul DirectX, apare în fereastră.

## 1.51.1 — copie mai rapidă
- Inventarul Windows din copia panoului se citește în câteva secunde. Citirea rolurilor instalate putea dura peste un minut și ținea pe loc copia și fila Reinstalare.

## 1.51.0 — pregătit pentru reinstalarea Windows-ului
- **Kit de reinstalare.** La fiecare copie, lângă fișierele `.smsafe` apare dosarul „Reinstalare”: programul panoului, `REINSTALARE.cmd` și pașii, cu IP-ul și numele serverului. Pe un Windows nou, dublu clic pe `REINSTALARE.cmd` instalează Python și panoul și readuce conturile, codurile 2FA, setările și site-ul. Nu mai e nevoie de GitHub ca să pornești.
- **Backup → Reinstalare** verifică dacă totul e salvat și în alt loc decât pe discul Windows-ului: panoul, site-ul, AI Hub, eSurvey Dosare, ARK, bazele de date, modelele AI. După o reinstalare arată pașii rămași, cu butoane, și ce era pe Windows-ul vechi și lipsește: partajări, conturi, reguli de firewall, sarcini, programe.
- **Copia panoului** cuprinde acum și site-ul firmei, ARK Manager (programul, conturile și setările; lumile au backup-ul lor) și un inventar al Windows-ului.
- **Accesul din internet** (panou, AI Hub, eSurvey Dosare) se pornește la loc cu un buton. Până acum, după o restaurare trebuia să-ți amintești adresele.
- IP-urile blocate și blocarea pe țări își refac singure regulile de firewall pe Windows-ul nou.
- `instalare.ps1` poate fi rulat din nou fără să ceară alt cont, fără să strice diacriticele din setări și fără să schimbe portul când accesul din internet e activ. Verifică semnătura programului de instalare Python și amprentele pachetelor.
- Reparat: scripturile panoului căutau sarcina „ServerManager” după nume, iar Windows Server are și el una. Acum o caută doar în dosarul ei.
- Reparat: dacă Windows nu putea decripta o clipă un secret (token, parolă, 2FA), prima salvare a setărilor îl pierdea.

## 1.50.1 — file mai clare în Backup
- „Setări” se numește acum **Panou și aplicații** și se deschide prima: copia panoului și starea copiilor făcute de AI Hub și eSurvey Dosare.
- „Dosare” se numește acum **Foldere**, ca să nu se confunde cu eSurvey Dosare. Joburile existente rămân neschimbate.

## 1.50.0 — starea copiilor eSurvey Dosare
- Backup → „Setări” arată și copia eSurvey Dosare, la fel ca pe cea a AI Hub: zilele și orele, dosarul, ultima copie și eroarea. Avertizează dacă e oprită sau dacă nu ai ales parola copiilor. E nevoie de eSurvey Dosare 1.3.1 sau mai nou.
- Copia eSurvey Dosare intră în alertele de backup eșuat sau ratat. Un eșec se anunță de la a treia încercare la rând.
- eSurvey Dosare nu mai e oprit (actualizare, restaurare) cât își face copia.

## 1.49.0 — AI Hub și eSurvey Dosare își fac singure copiile
- **Copia setărilor** cuprinde de acum doar panoul: setări, conturi, jurnal, inclusiv ce știe panoul despre aplicații (dosarul lor, tokenul GitHub, accesul din internet). AI Hub (de la 0.11.0) și eSurvey Dosare (de la 1.3.0) își salvează singure datele, complet și criptat. **Înainte de această versiune, actualizează cele două aplicații și fă în fiecare câte o copie.**
- Backup → „Setări” arată starea copiei făcute de AI Hub: programul, dosarul, ultima copie și eroarea. Avertizează dacă Hub-ul sau eSurvey Dosare au o versiune care nu își face copia, ori dacă în Hub copia nu e pornită.
- Copia Hub-ului intră în alertele de backup eșuat sau ratat. Un eșec se anunță abia după ce Hub-ul nu mai încearcă singur.
- Hub-ul nu mai e oprit (actualizare, mutarea documentelor, restaurare) cât își face copia.
- Datele celor două aplicații din copiile vechi ale panoului se pot restaura în continuare. O astfel de restaurare nu mai schimbă setările copiilor pe care și le fac aplicațiile.
- Reparat: dacă schimbai fila cât se încărca lista (Firewall, Trafic, Rețea, Windows Update, Stocare AI), un răspuns cu eroare venit târziu rămânea neafișat și producea o eroare în pagină.

## 1.48.1
- Reparat: actualizarea sau repornirea panoului închidea și eSurvey AI Hub și eSurvey Dosare, care reveneau abia după câteva minute. Acum se oprește doar panoul.
- Sarcini programate: codul 0xFFFFFFFF apare ca „Închisă forțat”.

## 1.48.0 — ARK după reinstalarea Windows-ului
- Aplicații → ARK Server Manager arată ce îi lipsește serverului ca managerul să ruleze și are un buton **„Pregătește și pornește”**: Node.js, Visual C++ 2013 și 2015–2022, DirectX, certificatul Amazon, regulile de firewall și pornirea automată cu Windows. Se instalează doar ce lipsește; setările, lumile și backup-urile nu se ating.
- Descărcările vin doar de la Microsoft și nodejs.org și se instalează numai dacă au semnătura digitală a producătorului.
- Portul panoului ARK se deschide doar pentru rețeaua locală. Porturile de joc se deschid pentru jucători doar dacă rămâne bifată opțiunea.
- Managerul rulează ca SYSTEM, așa că dosarele lui și ale serverelor de joc nu mai pot fi modificate de conturile obișnuite de pe server.

## 1.47.1
- Aplicații → ARK Server Manager: un clic deschide fereastra lui din panou, la fel ca la AI și eSurvey Dosare. Panoul ARK se deschide din butonul „Deschide în tab nou”. Alt+clic nu mai există.

## 1.47.0 — eSurvey Dosare
- Aplicații → **eSurvey Dosare**: tracker-ul dosarelor OCPI (cu programările, evidența lucrărilor, numerele CP și RGI-ul) devine aplicație pe server, pe portul 8700, cu conturi proprii. Se instalează și se actualizează dintr-un buton, din repository-ul krizzatul/ESRV-DOSARE.
- Accesul din internet se pornește din fereastra aplicației, ca la AI Hub: un nume al ei (ex. ocpi.esurvey.ro) pe portul public al panoului, cu certificat Let's Encrypt, parolă și cod 2FA. Nu se deschide niciun port nou în router.
- Panoul o repornește dacă se oprește și trimite alertă dacă nu răspunde de peste 5 minute (Setări → Notificări). Certificatul ei intră în alerta de expirare.
- Copia setărilor include datele eSurvey Dosare (toate versiunile dosarelor), cu restaurare separată. Dosarul aplicației e protejat în Fișiere și nu intră în backup-urile de dosare.
- Pentru numele publice se verifică acum și ce folosesc celelalte aplicații: panoul, AI Hub-ul și eSurvey Dosare nu pot avea același nume.

## 1.46.0 — eSurvey AI Hub din internet
- AI → eSurvey AI Hub → „Acces din internet”: Hub-ul primește un nume al lui (ex. ai.esurvey.ro), pe portul public al panoului, cu certificat Let's Encrypt. Nu se deschide niciun port nou în router.
- Din internet, Hub-ul cere mereu parolă și cod 2FA. Adresa din birou rămâne neschimbată.
- Înainte de activare se verifică DNS-ul și versiunea Hub-ului care rulează (minim 0.6.0). Hub-ul răspunde din internet abia după ce certificatul e valid; dacă nu vine, accesul rămâne oprit.

## 1.45.2
- Butonul „Răsfoiește…” apare acum peste tot unde se alege un dosar: Backup (sursă, destinație, copia setărilor), Baze de date (dosarul datelor, destinația backup-ului), Partajări, Setări → Dosare în Fișiere, dosarele ARK și eSurvey AI Hub.
- La o partajare nouă, numele din rețea se completează singur după dosarul ales.

## 1.45.1
- AI → Stocare: buton „Răsfoiește…” pentru alegerea dosarului. Arată discurile interne și dosarele de pe ele, care sunt goale, și poate propune un dosar nou.

## 1.45.0 — Stocare
- AI → Stocare: alegi unde stau modelele Ollama și documentele din eSurvey AI Hub (Hub 0.3.1 sau mai nou). Panoul mută fișierele și arată progresul; cele vechi se șterg abia după ce totul pornește din dosarul nou, iar la eroare revine singur.
- Dosarul nou al documentelor primește aceleași drepturi stricte, nu se poate deschide din Fișiere și nu intră în backup-urile de dosare. Copia setărilor îl urmează.
- Câmpul „Dosar modele” din setările Ollama a fost înlocuit de Stocare (schimba dosarul fără să mute modelele).

## 1.44.2
- Copia setărilor include și documentele din eSurvey AI Hub 0.3.0 (până la 1 GB). Baza lor e copiată corect chiar dacă Hub-ul lucrează. Peste 1 GB, copia se face fără documente și arată asta în istoric.

## 1.44.1
- AI → Ollama: buton „Verifică actualizarea”. Arată dacă există o versiune mai nouă pe GitHub, din ce dată e, cât se descarcă și un link spre noutăți. Butonul de actualizare spune acum exact la ce versiune treci.

## 1.44.0 — alerte noi și copia setărilor
- Alerte noi (Setări → Notificări, pornite implicit): backup eșuat sau care nu a rulat la ora lui (dosare, MariaDB, setări), eSurvey AI Hub oprit, Ollama oprit sau pe procesor, certificat care expiră în mai puțin de 14 zile, IP public schimbat.
- Backup → Setări și AI Hub: copie zilnică, criptată cu o parolă aleasă de tine, a setărilor și conturilor panoului și a datelor eSurvey AI Hub. Fiecare copie e recitită și verificată după scriere. Se poate restaura din panou, și după reinstalarea Windows-ului.
- La restaurare, adresa și portul panoului rămân cele actuale, iar fișierele înlocuite se păstrează în data\inainte_de_restaurare.
- Corectat: alerta „conectare de pe un IP nou” se putea repeta pentru același IP, pentru că lista de IP-uri cunoscute era suprascrisă.

## 1.43.0 — calitatea codului
Reparat:
- Backup: curățarea arhivelor vechi putea șterge arhivele altei lucrări din același dosar, dacă numele ei începea la fel (de ex. „Site” și „Site vechi”). Acum fiecare lucrare își atinge doar arhivele ei.
- Discuri: micșorarea fără mărime completată e refuzată (înainte trimitea la Windows mărimea 0). Înainte de formatare sau ștergere, panoul recitește discurile.
- Baze de date: bazele de sistem sunt protejate indiferent de majuscule („MySQL” = „mysql”) la drepturi și la restaurare.
- Verificarea rutelor fără autentificare semnalează și ce nu poate verifica, ca să nu dea un „OK” fals.

Intern (fără schimbări vizibile):
- app/main.py împărțit în app/routes (un modul pe subiect); static/app.js împărțit în static/js (un fișier pe aplicație).
- Teste noi pentru discuri, repornire, conturi Windows, sarcini, partajări, servicii, firewall și baze de date; test automat care deschide toate ferestrele într-un browser.
- Scoase pachetele nefolosite de când documentele s-au mutat în Hub (numpy, pillow, pypdf, pypdfium2; pillow avea o vulnerabilitate publicată) și codul rămas de la chat.

## 1.42.2
- Setările s-au mutat din desktop în bara de sus: butonul cu rotiță, lângă oră. Numărul roșu de pe el arată când e disponibilă o actualizare. Setările rămân și în meniul principal.

## 1.42.1
- Revenire la desktopul inițial (pictograme, dosare și widget-urile din dreapta), ca în 1.41.0. „Panoul de administrare” din 1.42.0 a fost scos.

## 1.42.0 — Panou de administrare
- Desktopul devine „Panou de administrare”: Acces rapid (Monitor resurse, Placă video, AI, Securitate), aplicațiile cu căutare (merge și fără diacritice; Enter deschide rezultatul unic) și filtre pe categorii, grupurile cu o scurtă descriere.
- Widget-urile stau într-o coloană „Monitorizare”, cu indicator dacă resursele sunt actualizate; pe telefon trec sub aplicații.
- Navigare mai bună din tastatură (Esc închide grupul și revine la el). Meniul de sus, ferestrele, gruparea și fundalurile rămân ca înainte.
- Test automat al interfeței (Chromium, date simulate) adăugat la verificările de pe GitHub.

## 1.41.0 — placa video în Monitor resurse
- Widget-ul Monitor resurse de pe desktop arată și placa video: încărcarea (GPU) și memoria plăcii (VRAM); la trecerea cu mouse-ul, numele plăcii, temperatura și consumul.
- Aplicația Monitor resurse → Acum: card „Placa video” (încărcare, VRAM folosit din total, temperatură) și grafic pe ultimele minute cu încărcarea și memoria plăcii. Istoricul avea deja placa video.
- Încărcarea plăcii video nu se colorează în roșu la valori mari: 100% în timpul lucrului AI e normal.

## 1.40.2
- Aplicația AI a fost mutată în dosarul Aplicații, alături de ARK Server Manager.

## 1.40.1
- Supraveghere eSurvey AI Hub: dacă Hub-ul e instalat dar nu răspunde (de ex. s-a oprit la pornirea serverului, iar sarcina Windows a rămas „Pregătită”), panoul îl repornește prin sarcina lui, sub LOCAL SERVICE, de cel mult 6 ori pe oră. Ultima repornire automată apare în AI → eSurvey AI Hub.

## 1.40.0 — AI și eSurvey AI Hub într-o singură aplicație
- Fereastra AI are acum patru secțiuni: Ollama, Modele, Acces din rețea și eSurvey AI Hub (stare, adresă, instalare, actualizare, „Deschide în tab nou”).
- Pictograma separată eSurvey AI Hub a fost scoasă din Aplicații.

## 1.39.3
- Pictograma eSurvey AI Hub deschide mereu fereastra Hub-ului: starea, adresa, actualizarea și butonul „Deschide în tab nou”. Nu mai e nevoie de Alt + clic.

## 1.39.2
- eSurvey AI Hub: când pe GitHub există o versiune nouă, clicul pe pictograma din Aplicații deschide fereastra Hub-ului (cu butonul „Actualizează la X”), nu direct Hub-ul. Altfel deschide Hub-ul, ca până acum.
- Pictogramele AI Hub și ARK arată la trecerea cu mouse-ul că Alt+clic deschide starea, actualizarea și setările.

## 1.39.1
- Fereastra AI: ordinea din stânga e acum Ollama, Modele, Acces din rețea; se deschide pe Ollama. Scurtătura „Chat și documente” a fost scoasă (Hub-ul se deschide din Aplicații).

## 1.39.0 — Ollama pe placa video pe Windows proaspăt instalat
- Cauza găsită pe BLADE: pe un Windows Server 2025 nou, biblioteca Microsoft Visual C++ din sistem (msvcp140.dll 14.32) e prea veche pentru componentele CUDA ale lui Ollama, care cădeau la pornire (0xC0000005); Ollama rămânea pe procesor.
- AI → Ollama verifică versiunea (minim 14.40) și, dacă e veche, afișează cauza și butonul „Instalează Visual C++ (Microsoft)”: pachetul oficial vc_redist.x64, instalat doar dacă are semnătură Microsoft validă; apoi Ollama repornește.
- Instalarea/actualizarea Ollama din panou instalează automat Visual C++ când e nevoie; supravegherea Ollama îl instalează și ea (o dată) dacă Ollama rulează pe procesor din această cauză.

## 1.38.0
- eSurvey AI Hub → Actualizare: arată versiunea instalată și pe cea de pe GitHub, cu noutățile dintre ele; butonul „Actualizează la X” apare doar când există o versiune nouă (altfel „Reinstalează”). „Verifică acum” reverifică imediat; altfel verificarea se reîmprospătează la 10 minute.
- Actualizarea instalează exact commit-ul verificat și afișat.

## 1.37.0 — 2FA doar la autentificare
- Codul 2FA se cere doar la autentificare. Operațiile sensibile, inclusiv cele cu impact mare (conturi, actualizări, acces din internet, chei API, instalarea AI Hub), cer doar confirmare; mutarea 2FA pe alt telefon cere parola; schimbarea parolei cere parola actuală.
- Setări → Acces și securitate → „cere codul 2FA și la operațiile sensibile” pornește din nou codul pentru toate aceste operații.

## 1.36.0
- eSurvey AI Hub → „Actualizează la ultima versiune”: descarcă ultima versiune din GitHub și reinstalează codul; conturile, conversațiile și documentele rămân. Cere codul 2FA.

## 1.35.2
- „Deschide AI Hub” nu mai folosește adresa panoului (ex. panou.esurvey.ro, care e publică), ci numele Hub-ului (hub.esurvey.ro) dacă DNS-ul îl trimite spre rețeaua locală, altfel IP-ul serverului din birou (ex. 192.168.50.101). Adresa apare și în fereastra Hub-ului.

## 1.35.1
- Instalarea AI Hub: scriptul nu mai cade la mesajele cu „✔” și diacritice (ieșirea Python e acum UTF-8).
- Dacă Hub-ul e găsit în C:\eSurveyAIHub dar nu răspunde (de exemplu după o instalare întreruptă), fereastra oferă „Instalează din nou”: codul se rescrie, datele rămân.

## 1.35.0 — instalarea eSurvey AI Hub din panou
- Aplicații → eSurvey AI Hub → „Instalează AI Hub”: descarcă ultima versiune din GitHub (commit fixat, arhivă verificată) în C:\eSurveyAIHub și rulează instalarea fără întrebări: mediu Python propriu, pachete verificate după hash, certificatul firmei, firewall doar pentru rețeaua locală, pornire automată sub LOCAL SERVICE.
- Se alege primul administrator al Hub-ului (parolă de minim 12 caractere); 2FA și-l configurează la prima autentificare în Hub. Parola nu se păstrează în panou.
- Cere codul 2FA; progresul și jurnalul instalării se văd în fereastră.
- Tokenul GitHub pentru Hub (opțional; altfel se folosește cel al actualizărilor) se păstrează criptat.

## 1.34.0 — Chat și Documente mutate în eSurvey AI Hub
- Aplicația AI din panou rămâne doar pentru infrastructură: modele, acces din rețea (chei API) și Ollama (serviciu, jurnal, supraveghere placă video).
- Chat-ul și Documentele (colecții, OCR, căutare, indexare automată) au fost scoase din panou; se folosesc din eSurvey AI Hub („Chat și documente ↗” în bara AI).
- Datele existente nu au fost șterse: conversațiile, colecțiile, indexurile și fișierele încărcate rămân în data\ai, pentru mutarea în Hub.

## 1.33.6
- AI Hub: portul implicit e acum 8600, iar portul intern ales la activarea adresei publice nu mai poate fi cel al Hub-ului, chiar dacă Hub-ul e oprit în acel moment.

## 1.33.5
- Adresa publică: dacă Python nu poate verifica certificatul GitHub la descărcarea serverului web (Windows proaspăt instalat), descărcarea se face automat prin Windows (PowerShell), care își aduce singur certificatele lipsă.
- Arhiva serverului web (Caddy 2.8.4) e verificată după amprenta SHA-256 oficială înainte de instalare.

## 1.33.4 — corecție urgentă
- Repară 1.33.2/1.33.3: pe Windows panoul închidea toate conexiunile (pagină goală, ERR_EMPTY_RESPONSE). Verificarea certificatelor prin Windows se aplica greșit și conexiunilor care vin spre panou; acum se aplică doar conexiunilor pe care le face panoul (descărcări, actualizări, alerte).

## 1.33.3
- Adresa publică: din birou, panoul răspunde sigur și la adresa IP (ex. https://192.168.50.101:8443), cu certificatul local al serverului web (browserul avertizează, ca înainte); Caddy primește numele implicit pentru conexiunile fără nume.
- Caddy nu-și mai adaugă autoritatea locală de certificare în certificatele de încredere ale serverului.

## 1.33.2
- Conexiunile HTTPS ale panoului (descărcarea Caddy, actualizări, adresa IP publică, alerte) verifică certificatele prin Windows. Pe un Windows proaspăt instalat (ex. Windows Server 2025) apăreau erori „CERTIFICATE_VERIFY_FAILED”, pentru că Python nu știa să ceară certificatele rădăcină pe care Windows le aduce la nevoie.

## 1.33.1
- Fișiere: dosarul eSurvey AI Hub e protejat ca dosarul panoului: codul lui nu mai poate fi modificat, încărcat, redenumit sau șters din Fișiere, iar datele lui (conturi, conversații, chei) nu pot fi citite sau descărcate.
- Backup: datele eSurvey AI Hub nu intră în arhivele de backup obișnuite, la fel ca datele panoului.

## 1.33.0 — eSurvey AI Hub în „Aplicații”
- Pictogramă nouă „eSurvey AI Hub” în dosarul Aplicații, lângă ARK: un clic deschide Hub-ul într-un tab nou (Alt + clic arată fereastra cu starea).
- Panoul găsește singur Hub-ul (după procesul care rulează, sarcina Windows „eSurveyAIHub” sau dosarul C:\eSurveyAIHub), citește portul din configurarea lui și verifică dacă răspunde. Dacă nu-l găsește, îi poți da dosarul din fereastră.
- Conturile și conversațiile Hub-ului rămân în Hub, separate de conturile acestui panou.

## 1.32.0 — AI: răspunsuri mai bune din documente
- Căutare hibridă: după sens și după cuvintele exacte (numere de articole, „HG 1112”, numere cadastrale), combinate; ce scrii exact nu se mai pierde printre fragmente doar „asemănătoare”.
- Citare pe articole: la indexare se recunosc articolele actelor normative („Art. 32”, „ARTICOLUL 32”, „Art. 32^1”); sursele arată pagina și articolul, iar modelul e rugat să pomenească articolul. Dacă întrebi de „art. 32”, fragmentele din articolul 32 vin primele. Pentru colecțiile existente apasă o dată „Reindexează tot” (paginile scanate deja citite nu se mai citesc din nou).
- Versiunile documentelor: un document înlocuit (ex. o versiune veche a Ordinului 600) se marchează „Versiune veche”: rămâne în colecție, dar nu mai e folosit la răspunsuri. În „Caută…” poți include și versiunile vechi.
- Indexare automată: la 5 minute panoul verifică dosarele colecțiilor; fișierele noi, modificate sau șterse (inclusiv cele puse prin rețea) se indexează singure, după ce s-au terminat de copiat. Se poate opri pe fiecare colecție.

## 1.31.5
- AI → Documente: suport pentru GLM-OCR ca model de citire a scanărilor (primește comanda lui specifică); adăugat în modelele recomandate.

## 1.31.4
- AI → Chat: răspunsurile din documente nu mai ies goale sau tăiate: modelul primește o memorie de lucru (context) de cel puțin 16K când folosește documentele, iar mesajele vechi care nu mai încap sunt lăsate deoparte (se spune sub răspuns).
- Dacă un răspuns e totuși întrerupt, gol sau s-a umplut contextul, panoul spune clar ce s-a întâmplat și ce poți face, în loc de un mesaj gol.

## 1.31.3
- AI → Documente: progresul indexării se vede în timp real: bară și procent pentru total și pentru fișierul curent, pasul în lucru (ex. „citire pagina 2 din 4”), de cât timp rulează pasul, încărcarea plăcii video și ultimul text citit de model.
- Butonul „Indexează … fișiere noi” nu mai apare cât timp indexarea rulează.

## 1.31.2
- După o actualizare, browserul folosește imediat noua interfață (nu mai rămâne cu versiunea veche din memoria lui, care putea cere confirmări fără câmpul pentru codul 2FA).

## 1.31.1
- AI: Ollama pornește la 90 de secunde după pornirea serverului, ca driverul plăcii video să fie gata.
- AI: dacă Ollama a pornit totuși doar pe procesor, deși placa e văzută și driverul e bun, panoul îl repornește automat (de cel mult două ori).
- AI: mesajul „rulează pe procesor” nu mai dă vina pe driver când driverul e bun.

## 1.31.0 — securitate (audit, partea 2)
- Secretele salvate (secretele 2FA, tokenul GitHub, parolele iDRAC, MariaDB și de email, webhook-ul Discord) sunt criptate pe disc cu DPAPI; un config.json copiat de pe server nu le mai conține în clar. Cele vechi se criptează automat la pornire.
- Actualizări: se descarcă exact commit-ul verificat (și afișat cu noutățile), cu verificarea versiunii; arhivele sunt limitate și după dezarhivare; pachetele Python au versiuni fixe verificate după hash (requirements.lock); la eșec sau la revenire se refac și pachetele Python, nu doar fișierele.
- Backup: citește dintr-o copie de umbră (VSS) a volumului, ca fișierele deschise să fie consistente; scrierile în istoric și în lista de lucrări nu se mai pot pierde una pe alta.
- Limite: cererile prea mari sunt refuzate înainte de a fi citite; verificarea spațiului liber la încărcare; API-ul AI din rețea limitat la 120 de cereri pe minut; memoria limitatorului se curăță singură; verificarea parolei nu mai blochează panoul.
- AI → Documente: citirea paginilor reîncearcă erorile trecătoare, iar fișierele eșuate se reiau la următoarea actualizare; fișierele citite doar parțial sunt marcate; indexul se scrie atomic și un index nepotrivit e refuzat.
- iDRAC: la prima conectare parola nu pleacă înainte de fixarea certificatului; poți da amprenta copiată din iDRAC pentru verificare.
- Site: numărarea vizitatorilor folosește un identificator cu cheie aleatoare (nu mai poate fi legat de IP).
- Teste automate (35) și verificare continuă pe GitHub (teste Linux și Windows, vulnerabilități în pachete, analiză statică).

## 1.30.0 — securitate (audit, partea 1)
- Fișiere: dosarul Server Manager nu mai poate fi modificat din panou (editare, încărcare, dosare noi, redenumire, ștergere), cu excepția dosarului site-ului; dosarul de date (parole, secrete 2FA, chei) nu mai poate fi nici listat, citit sau descărcat. Aceleași reguli pentru backup-uri și destinația backup-ului bazelor de date; datele panoului nu mai intră în arhivele de backup.
- Acțiuni critice cer mereu codul 2FA, chiar dacă e setat „doar la autentificare”: conturile panoului, mutarea 2FA (cere și parola), schimbarea parolei, actualizarea și revenirea panoului, sursa actualizărilor, accesul și adresa publică, certificatul, conturile Windows, cheile API AI.
- Protecție împotriva ghicirii codului 2FA: după 5 coduri greșite sesiunea se închide, iar codurile sunt blocate 15 minute.
- Date greșite trimise panoului primesc eroarea 400 cu mesaj clar, nu eroare internă 500.
- Istoricul de performanță ignoră liniile stricate sau fără oră în loc să se oprească.
- Drepturile Windows pe dosarul panoului se restrâng automat (doar SYSTEM și Administratori; datele nici măcar citibile de alte conturi); verificare nouă în Securitate.
- Instalarea nouă deschide implicit panoul doar pentru rețeaua locală.
- Teste automate noi pentru toate cele de mai sus.

## 1.29.0
- AI → Documente: PDF-urile scanate și imaginile (.jpg, .png, .tif, .bmp) sunt citite pagină cu pagină cu un model care înțelege imagini (implicit qwen3-vl:8b), apoi indexate ca restul. Textul citit se păstrează, deci o reindexare nu le mai citește din nou.
- Fișierele scanate sărite înainte se citesc automat la următorul „Actualizează”, după ce descarci modelul de imagini.
- Ollama → Setări: „Model pentru citirea scanărilor” (gol = oprit).
- Se instalează automat bibliotecile pillow și pypdfium2.

## 1.28.0
- AI → Chat: imagini. Atașezi poze, planuri scanate sau capturi (buton „Imagine”, lipire cu Ctrl+V sau tragere în chat), iar modelele care înțeleg imagini (marcate cu 👁) răspund despre ele. Imaginile se micșorează în browser și rămân pe server, separat pentru fiecare utilizator.
- Modele: insigna „👁 imagini” la modelele care le înțeleg; qwen3-vl:8b adăugat în recomandate.

## 1.27.9
- AI → Documente: lista colecțiilor nu mai rămâne la „Se încarcă…” când revii în tab; erorile de încărcare sunt afișate.

## 1.27.8
- AI → Modele: modelele pe care Ollama le raportează cu 0 VRAM (ex. bge-m3) nu mai apar greșit „pe procesor”; panoul verifică în jurnal câte straturi sunt de fapt pe placă.
- Recomandate: nomic-embed-text (orientat pe engleză) înlocuit cu qwen3-embedding:4b (multilingv).

## 1.27.7
- AI → Modele: „Încarcă” la modelele de embedding (ex. bge-m3:latest) dădea eroarea „does not support generate”. Acum panoul întreabă Ollama ce știe modelul și îl încarcă corect; butonul „Implicit” nu mai apare la modelele de embedding.
- AI → Modele: lista se reîmprospătează la 2 secunde doar cât se descarcă un model, altfel la 15 secunde (jurnalul lui Ollama nu se mai umple cu cereri repetate).

## 1.27.6
- AI → Ollama → Setări: opțiunea „Jurnal detaliat” (OLLAMA_DEBUG), pentru a vedea în jurnal de ce nu e găsită placa video; Ollama repornește singur la schimbare.

## 1.27.5
- AI → Ollama: buton „Descarcă jurnalul” pentru jurnalul complet al lui Ollama (fișier .log cu numele serverului și data).

## 1.27.4
- AI → Ollama: rând nou „Rulează pe” (placa video cu numele și memoria ei, sau „doar procesor”), bibliotecile CUDA incluse în Ollama și un avertisment clar când Ollama nu vede placa video, cu cauza obișnuită (driver NVIDIA sub 551.61 sau, pentru CUDA 13, sub seria 580).
- AI → Ollama: jurnalul lui Ollama direct în panou, cu filtru „doar placa video și erori”.
- AI → Modele: modelele încărcate pe procesor în loc de placa video apar cu roșu („pe procesor”); dacă doar o parte e pe placă, se arată procentul rămas pe procesor.

## 1.27.3
- AI → Modele: lista „Modele instalate” rămânea la „Se încarcă…” când reveneai pe tab. Reparat.
- Descărcarea modelelor nu se mai oprește cu „timed out” când Ollama verifică straturile mari (se așteaptă până la 30 de minute între mesaje); dacă legătura se întrerupe totuși, panoul verifică dacă modelul a ajuns complet, iar altfel îți spune să apeși din nou Descarcă (continuă de unde a rămas). Progresul arată stratul mare al modelului, nu fișierele mici de la final.
- Recomandări: adăugat qwen3.5:9b.

## 1.27.2
- AI → Documente: colecțiile pot avea acum dosarul lor propriu pe server (biblioteca AI, implicit D:\AI\Documente\<nume>). Din panou creezi subdosare, încarci fișiere (mai multe odată sau trăgându-le cu mouse-ul în listă, până la 200 MB fiecare) și le ștergi; indexarea pornește singură după încărcare.
- Navigator de fișiere pentru fiecare colecție, cu starea fiecărui document: indexat, de indexat, sărit (ex. scanat, fără text) sau ignorat (alt tip de fișier).
- La ștergerea unei colecții din biblioteca AI poți alege să ștergi și dosarul ei cu fișierele. Colecțiile făcute din dosare existente rămân doar citite (fișierele lor nu se șterg din AI).

## 1.27.1
- AI → Modele: listă nouă „Toate modelele disponibile (ollama.com)”, cu căutare, filtru după capabilități (unelte, gândire, imagini, embedding) și sortare (populare / noi). Fiecare model arată descrierea, numărul de descărcări și mărimile; mărimile sunt colorate după cât de bine intră în placa video (verde = intră complet, portocaliu = parțial, roșu = prea mare) și se descarcă dintr-un clic. „Variante…” arată toate variantele (ex. qwen3:14b-q8_0) cu mărimea fișierului.
- Reparat: lista modelelor instalate rămânea la „Se încarcă…” când niciun model nu era încărcat pe placă (versiunile noi de Ollama trimit o listă goală ca „null”).

## 1.27.0
- Secțiune nouă „AI” pe desktop, cu Ollama (modele AI locale, rulate pe placa video):
  - Ollama: instalare și actualizare din panou cu arhiva oficială de pe GitHub (verificată SHA-256), pornire automată la pornirea serverului (cont SYSTEM), ascultă doar pe 127.0.0.1; dosarul modelelor, timpul de păstrare în placă și contextul se setează din panou.
  - Modele: lista modelelor instalate (mărime, parametri, cuantizare, dacă sunt încărcate pe placă și cât VRAM folosesc), descărcare cu progres, încărcare/descărcare din placă, model implicit, ștergere; recomandări potrivite pentru Tesla T4.
  - Chat: conversații cu răspuns în timp real, raționamentul modelelor care „gândesc” (ex. qwen3) într-un bloc separat, cod formatat, oprire generare, conversații salvate pe server pentru fiecare utilizator.
  - Documente: colecții din dosarele de pe server (PDF, Word .docx, .txt, .md, .csv, .html), indexate incremental cu un model de embedding (implicit bge-m3); în chat alegi colecția și modelul răspunde din documente, cu trimiteri [1][2] la fișier și pagină; căutare directă în colecție; lista fișierelor sărite (ex. scanate).
  - Acces din rețea: calculatoarele din birou pot folosi modelele prin panou (/ai/v1 compatibil OpenAI și /ai/api nativ Ollama), doar de pe adrese din rețeaua locală, cu chei API (păstrate doar ca amprentă, cu ultima folosire și numărul de cereri); doar folosire, niciodată descărcare sau ștergere de modele.
- Biblioteci noi: numpy și pypdf (se instalează automat la actualizare).

## 1.26.0
- Aplicație nouă „Placă video” (Sistem), pentru plăcile NVIDIA (ex. Tesla T4), citită cu nvidia-smi la 5 secunde: temperatură, încărcare, memorie video, consum față de limită, frecvență, starea (P0–P8) și modul (TCC/WDDM), driverul și versiunea CUDA, erori ECC, graficul ultimei ore și programele care folosesc placa.
- Explică de ce placa nu merge la frecvența maximă (repaus, limită de consum, temperatură, încetinire hardware) și avertizează dacă driverul e prea vechi pentru programele AI (CUDA sub 12).
- Monitor → Istoric: grafic nou cu încărcarea, temperatura și consumul plăcii video, pe 24 h / 7 / 30 / 90 de zile.
- Alerte noi: „Placa video: temperatură” (peste prag 2 minute sau încetinire din cauza căldurii; pragul se setează în Alerte, implicit 85 °C) și „Placa video nu mai răspunde”.

## 1.25.1
- Procesorul se măsoară acum ca în Task Manager: contorul Windows „% Processor Utility”, care ține cont de frecvența reală a procesorului. Înainte panoul folosea „% Processor Time” (doar timpul ocupat), care pe BLADE ieșea cu ~10 puncte mai mult când procesoarele merg sub frecvența de bază (ex. 1,3 GHz din 2,4 GHz).

## 1.25.0
- Buton nou de alimentare în bara de sus: repornirea sau oprirea serverului acum, peste un număr de minute sau la o oră anume, cu motiv opțional. Oprirea cere scrierea numelui serverului. După o repornire imediată, pagina se reîncarcă singură când panoul revine.
- Programarea activă apare în bara de sus („Repornire la 03:00”) și se anulează dintr-un clic; include și repornirile programate din Windows Update.
- Punct portocaliu pe buton când Windows cere o repornire (actualizări, componente, fișiere în așteptare), plus de cât timp funcționează serverul.
- Alertă nouă (Discord/email): „Repornire / oprire din panou”.

## 1.24.1
- Test de viteză: cererile se trimit ca de la un browser (Cloudflare bloca cererile cu identitatea implicită a Python), ping-ul se măsoară prin conexiune TCP, iar dacă Cloudflare nu răspunde, descărcarea se măsoară cu serverele Hetzner sau OVH. Mesajele de eroare spun acum cauza reală (HTTP 403, DNS, firewall, certificat).

## 1.24.0
- Aplicație nouă „Rețea” (Securitate și rețea):
  - Plăcile de rețea: stare, viteza legăturii, IPv4/IPv6 (DHCP sau statică), gateway, servere DNS, MAC și MTU, traficul de acum și total, erori și pachete pierdute. Schimbarea serverelor DNS (cu variante gata: Cloudflare, Google, Quad9, automat), activarea/dezactivarea plăcilor secundare (placa principală e protejată) și golirea memoriei DNS.
  - Diagnostic: ping, traceroute (cu numele și țara fiecărui router), test de port TCP și interogare DNS (A, AAAA, MX, TXT, CNAME, NS, PTR, SOA, SRV, CAA), cu întrebare către un anumit server DNS; teste rapide dintr-un clic.
  - Test de viteză al internetului serverului (ping, variație, descărcare, încărcare) cu serverele Cloudflare și istoricul ultimelor 20 de teste.

## 1.23.1
- Discuri: fereastra „Micșorează” se deschide imediat. Limita minimă (pe care Windows o calculează încet pe discurile mari) apare în fereastră când e gata și se calculează din timp, de cum selectezi partiția; rezultatul se păstrează 10 minute.
- Discuri: „Extinde” nu mai așteaptă deloc, maximul vine din spațiul nealocat de după partiție.

## 1.23.0
- Codul 2FA se cere acum doar la autentificare. Operațiile sensibile (conturi, discuri, partajări, firewall, setări) cer doar o confirmare.
- Opțiune nouă în Securitate → Cont și sesiuni: „cere codul 2FA și la operațiile sensibile”. Pornirea ei nu cere cod; oprirea cere întotdeauna codul.

## 1.22.0
- Aplicație nouă „Discuri” (Date), ca Disk Management din Windows:
  - Lista volumelor (literă, etichetă, sistem de fișiere, stare, capacitate, spațiu liber) și harta grafică a fiecărui disc, cu partițiile și spațiul nealocat.
  - Operații: etichetă, schimbare sau scoatere literă, extindere, micșorare (cu limitele calculate de Windows), partiție nouă în spațiul nealocat, formatare, ștergere partiție, inițializare disc nou (GPT), disc online/offline. Toate, în afară de etichetă, cer codul 2FA; formatarea și ștergerea cer și scrierea literei.
  - Protecții: partițiile de sistem, pornire, EFI, recuperare, C:, volumul panoului și cel cu fișierul de paginare nu se șterg, nu se formatează și nu-și schimbă litera; volumele cu partajări în rețea la fel, până oprești partajările; discul de sistem nu poate fi scos offline.

## 1.21.1
- Pictograme noi, în stilul celorlalte (negru cu roșu), pentru Sarcini programate, Conturi Windows, Copii de umbră și Partajări în rețea.

## 1.21.0
- Aplicație nouă „Partajări în rețea” (Date):
  - Partajarea unui dosar în rețeaua locală, cu drepturi pe conturi Windows sau grupuri (control total / citire și scriere / doar citire); drepturile pe dosar (NTFS) se acordă automat; opțional fiecare vede doar dosarele la care are acces și criptarea traficului. Creare, modificare și oprire cu cod 2FA.
  - Adresa fiecărei partajări (\\BLADE\nume și \\IP\nume), copiată dintr-un clic.
  - „Cine e conectat”: calculatoarele și conturile conectate, fișierele deschise; deconectare și închiderea unui fișier rămas blocat.
  - „Siguranță”: portul 445 deschis spre internet (cu „Doar LAN” dintr-un clic), SMBv1, semnarea SMB, partajări unde oricine poate scrie.
  - Protecții: nu se partajează discuri întregi, dosarele Windows sau dosarul panoului; doar dosare din locațiile permise ale aplicației Fișiere.
- Fișiere: buton „Partajează” lângă fiecare dosar.

## 1.20.0
- Monitor → „Istoric”: performanța pe ultimele 24 de ore, 7, 30 sau 90 de zile (CPU mediu și maxim, RAM, rețea, disc, temperatură și consum din iDRAC), cu rezumat: vârf CPU, trafic total, temperatură maximă, consum mediu și kWh. Se înregistrează un punct pe minut, păstrat 90 de zile.
- Aplicație nouă „Sarcini programate” (Sistem): sarcinile din Task Scheduler, cu ultima rulare și rezultatul ei în cuvinte, următoarea rulare și când rulează; pornire, oprire, activare și dezactivare. Sarcinile panoului nu pot fi dezactivate de aici.
- Aplicație nouă „Conturi Windows” (Securitate și rețea): conturile locale cu stare, administratori, drept de Remote Desktop, ultima autentificare și data parolei; cont nou, schimbare parolă (cu generator), activare/dezactivare, administrator, Remote Desktop, ștergere — toate cu cod 2FA. Ultimul administrator activ și conturile încorporate sunt protejate.
- Aplicație nouă „Copii de umbră” (Date): copiile VSS pe fiecare volum, creare imediată, ștergere (2FA), program zilnic (sarcina „ServerManager-VSS”), spațiul alocat copiilor; răsfoirea unei copii și restaurarea unui fișier sau dosar lângă original, fără să suprascrie nimic.

## 1.19.0
- Informații sistem → „Test memorie”:
  1. Test rapid cu serverul pornit: ocupă o parte din memoria liberă (păstrând o rezervă de min. 8 GB sau 10% pentru Windows și programe), scrie 6 modele de biți și verifică la citire; rulează într-un proces separat, cu prioritate scăzută, se poate opri oricând; istoricul testelor; alertă dacă găsește erori.
  2. Erorile corectate de memoria ECC din jurnalul Windows (WHEA) în ultimele 30 de zile și starea fiecărui modul din iDRAC.
  3. Test complet Windows Memory Diagnostic, programat la următoarea repornire (cu cod 2FA), cu rezultatul ultimului test afișat după pornire.

## 1.18.0
- Securitate, etapa 3:
  - Țara fiecărui IP (din baza DB-IP descărcată la Blocare pe țări): la conexiunile active, autentificările Windows, conexiunile blocate de firewall și la IP-urile blocate automat; casete noi „Din ce țări”.
  - Trafic și acces → Trafic: istoric pe zile (primit / trimis, ultimele 30 de zile), adunat minut cu minut.
  - Securitate → Istoric atacuri: IP-uri blocate pe zile, din ce țări vin, motivele (parole greșite / scanarea panoului) și ultimele blocări; istoricul se păstrează pe termen lung.
  - Alerte noi: port nou deschis pe toate interfețele și conectare Remote Desktop de pe o adresă din internet (cu țara).
- Reparat: graficul de trafic afișa „undefined” la valori sub 1 B/s.

## 1.17.0
- Securitate, etapa 2 — aplicația Firewall are acum trei taburi:
  - „Reguli”: lista de până acum, plus butonul „Doar LAN” care restrânge dintr-un clic o regulă deschisă spre oricine la rețeaua locală.
  - „Deschis spre internet”: porturile pe care serverul ascultă și pe care firewall-ul le permite de oriunde, cu programul, regula și marcajul porturilor riscante; fiecare se poate restrânge la rețeaua locală.
  - „Blocare pe țări”: (1) acces doar din țările alese (implicit panoul și Remote Desktop; restul internetului e blocat pe acele porturi, rețeaua locală și IP-urile de încredere rămân permise) și (2) țări blocate complet, pe toate porturile. Folosește baza gratuită DB-IP, descărcată pe server și actualizată lunar, odată cu regulile. Panoul refuză o configurație care ți-ar bloca propriul IP; aplicarea cere codul 2FA.

## 1.16.0
- Securitate, etapa 1:
  - Limitarea cererilor spre panou (max. 900/minut pe IP) și oprirea scanerelor: un IP public cu 40 de cereri suspecte în 10 minute (adrese inexistente, fără sesiune) e oprit 15 minute și trimis blocării automate din firewall. IP-urile din rețeaua locală nu sunt blocate niciodată.
  - Antete de securitate suplimentare (Permissions-Policy, COOP/CORP, CSP mai strict).
  - Verificare automată că nicio rută a panoului nu e accesibilă fără autentificare (în aplicația Securitate și în tests/test_securitate.py).
  - Verificări noi, cu reparare dintr-un clic: porturi riscante deschise spre internet (cu lista porturilor și a regulilor), semnarea SMB, LLMNR, SSL 3/TLS 1.0/1.1, Print Spooler, Remote Registry, WinRM, PowerShell 2.0, WDigest, protecția LSA, acces anonim, NTLMv2, AutoRun, acțiunea implicită a firewall-ului, jurnalul firewall, protecția din cloud și PUA a antivirusului.
  - Verificările sunt grupate pe categorii.

## 1.15.3
- Pictograme: eliminate dungile verticale de pe margini (strălucirea pictogramelor vecine din imaginea originală).

## 1.15.2
- Pictograme noi (negru cu roșu) pentru toate aplicațiile: Securitate, Firewall, Trafic și acces, Fișiere, Backup, Site web, Baze de date, ARK Server Manager și Setări; pictogramele grupului Sistem au aceeași mărime ca restul.

## 1.15.1
- Pictograme noi (negru cu roșu) pentru aplicațiile din grupul Sistem: Monitor resurse, Informații sistem, Hardware (iDRAC), Windows Update, Procese, Servicii, Jurnal.

## 1.15.0
- Eliminat aspectul „Panou” (temă închisă, meniu lateral, Dashboard): rămâne doar desktopul în stil Synology. Butonul de comutare din bara de sus și opțiunea „Aspect implicit” din Setări au fost scoase.

## 1.14.0
- Alerte pe Discord și pe email (Setări → Notificări): conectare de pe un IP nou, atacator blocat, disc aproape plin (prag reglabil), procesor sau memorie la limită 10 minute, serverul a pornit, panoul a repornit după o eroare, server web oprit, ARK Manager oprit, actualizări (panou / Windows) și problemele hardware din iDRAC. Mesaj și la rezolvarea problemei, reamintire la 12 ore, maxim 30 de mesaje pe oră. Butoane de test și istoricul alertelor trimise. Schimbarea destinațiilor cere codul 2FA; webhook-ul și parola nu se mai trimit înapoi în browser.
- Aplicație nouă „Hardware (iDRAC)”: starea serverului Dell citită prin Redfish — temperaturi, ventilatoare, consum, surse de alimentare, discurile fizice din RAID (stare, durată de viață, defecțiuni prezise), volumele RAID și jurnalul hardware. Certificatul iDRAC e fixat la prima conectare. Card „Hardware” în Dashboard.

## 1.13.0
- Aspect nou „Panou”: temă închisă, meniu fix în stânga cu toate aplicațiile, aplicația activă pe tot ecranul și un Dashboard cu carduri live (CPU, memorie, stocare pe volume, rețea, încărcare, starea generală). Pe telefon meniul se deschide din butonul din stânga sus.
- Desktopul în stil Synology rămâne. Butonul din bara de sus comută între aspecte în browserul curent; aspectul implicit se alege din Setări → General.

## 1.12.1
- Informații sistem: producătorul modulelor RAM apare cu nume (Samsung, SK hynix, Micron…) în loc de codul JEDEC; procesoarele identice se grupează („2 × Xeon…”); modul firmware (UEFI / BIOS clasic) se detectează corect; memoria maximă nu mai e umflată de 1024 de ori pe serverele Dell; virtualizarea folosită de Hyper-V nu mai apare ca „nu”; procentul ocupat apare lângă bara volumelor; notă pentru discurile logice RAID (PERC).

## 1.12.0
- Aplicație nouă „Informații sistem” (grupul Sistem): configurația completă a calculatorului — procesor, module de memorie (sloturi, tip, viteză, cod), placă de bază, BIOS/UEFI, Secure Boot, TPM, plăci video și monitoare, discuri (stare, temperatură, uzură, ore de funcționare, erori), volume, plăci de rețea (IP, gateway, DNS, MAC), sunet și Windows. Buton „Descarcă raportul” (fișier text).

## 1.11.0
- Statistici site: accesările de pe IP-urile marilor furnizori cloud (Amazon AWS, Google Cloud, Microsoft Azure, Oracle, DigitalOcean, Linode) sunt excluse — sunt roboți, chiar dacă se prezintă ca browser. Numărul lor apare lângă totaluri (detalii la trecerea cu mouse-ul). Listele oficiale de IP-uri se descarcă de pe server săptămânal (data/cloud_ranges.json).

## 1.10.3
- Statistici site: verificările Let's Encrypt (/.well-known/acme-challenge/…) nu mai sunt numărate ca vizite; accesările venite de pe IP-ul public al serverului, din rețeaua locală sau de pe domeniile proprii apar ca „Intern”, nu ca sursă externă.

## 1.10.2
- Site web → Setări: câmp nou „Afișează site-ul și la” — domenii pe care site-ul apare direct, fără redirecționare (ex: esrv.go.ro). Panoul rămâne pe portul lui (esrv.go.ro:8443).

## 1.10.1
- Reparat: Site web → Setări apărea gol, fără comutatorul „Site activ” (lipsea din pagină, iar completarea câmpurilor se oprea cu eroare).

## 1.10.0
- Adresa publică acceptă și alte domenii pe același port (ex: www.esurvey.ro:8443 pe lângă esrv.go.ro:8443): Setări → Acces → „Alte domenii pentru panou”. Doar Caddy se reîncarcă, panoul nu repornește; certificatul se cere automat, iar un domeniu fără certificat în 2 minute e scos singur din listă.

## 1.9.4
- Butonul „Oprește” al serverului web e refuzat cât timp adresa publică e activă (ar fi făcut panoul inaccesibil). Site-ul se poate opri separat din „Site activ”.

## 1.9.3
- Pictograma ARK Server Manager e acum în dosarul „Aplicații” de pe desktop; la clic se deschide panoul ARK direct într-un tab nou. Fereastra cu starea serverelor se deschide cu Alt+clic.

## 1.9.2
- Repornirea panoului nu mai poate rămâne blocată: dacă serverul web nu se oprește în 5 s e oprit forțat, iar după încă 5 s procesul iese și supraveghetorul îl pornește din nou. Locul blocajului se scrie în data/crash.log.
- Actualizarea oprește acum corect procesul real al panoului (python.exe din .venv e doar un lansator, iar procesul pornit de el rămânea activ cu codul vechi).
- Panoul își dă seama că rulează sub supraveghetor și când acesta e dintr-o versiune mai veche.

## 1.9.1
- Adresa publică (esrv.go.ro:8443) refăcută ca să nu mai poată lăsa panoul inaccesibil:
  - portul intern se alege testând efectiv ocuparea lui (Windows/Hyper-V rezervă blocuri de porturi în care nimic nu poate porni — cauza erorii 502);
  - dacă panoul nu poate porni pe portul intern, revine automat pe 8443 direct, oprește Caddy și afișează motivul în Setări → Acces;
  - trecerea continuă și după repornire (stare salvată în data/public_state.json); dacă certificatul nu vine în 2 minute, revine singur;
  - jurnalul Caddy se scrie în caddy/logs/caddy.log, iar ultimele linii apar în mesajul de eroare.
- Site-ul web nu mai pornește implicit pe 80/443 dacă nu e activat (comutator „Site activ” în Site web → Setări).

## 1.9.0 — 11.12.2026
- Nou: adresă publică pentru panou cu certificat real Let's Encrypt (ex: https://esrv.go.ro:8443), din Setări → Acces și securitate
  - instalează singur serverul web Caddy dacă lipsește; certificatul se reînnoiește automat
  - panoul trece în spatele lui Caddy (ascultă doar intern); IP-ul real al vizitatorilor se păstrează pentru blocări și jurnal
  - verifică înainte că domeniul indică spre IP-ul serverului
  - plasă de siguranță: dacă certificatul nu se obține în 2 minute, panoul revine automat la varianta anterioară
  - rezervă pentru birou: panoul rămâne accesibil și la https://IP-local:8443
- Site web: se servește doar după ce bifezi „Site activ” (după ce DNS-ul domeniului indică spre server)

## 1.8.3 — 11.12.2026
- Reparat: „Failed to fetch” după deschiderea aplicației ARK. Cauza nu era o cădere a panoului: afișarea panoului ARK (cu alt certificat, pe aceeași adresă) făcea Chrome să retragă acceptul pentru certificatul Server Manager. Panoul ARK se deschide acum doar în tab nou
- Mesaj clar când browserul nu poate ajunge la panou, în loc de „Failed to fetch”

## 1.8.2 — 11.12.2026
- Reparat: după actualizarea la 1.8.1 panoul se putea opri la câteva secunde după pornire (își modifica propria sarcină Windows în timp ce rula). Trecerea pe supraveghetor o face acum scriptul de repornire, cu panoul oprit

## 1.8.1 — 11.12.2026
- Reparat: deschiderea aplicației ARK Server Manager putea opri panoul. Acum citește detaliile doar pentru procesele node.exe și ArkAscendedServer.exe, nu pentru toate procesele de pe server
- Nou: supraveghetor care repornește automat panoul în câteva secunde dacă procesul cade din orice motiv
- Nou: cauza unei eventuale căderi se scrie în data\crash.log

## 1.8.0 — 11.12.2026
- Pictogramă nouă pe desktop: „ARK Server Manager”
  - găsește singur managerul ARK (după proces, sarcina Windows sau dosarele obișnuite)
  - arată dacă managerul rulează, ce servere sunt pornite, harta, clusterul, portul, CPU și RAM pentru fiecare
  - deschide panoul ARK Manager în tab nou sau direct într-o fereastră (dacă ARK Manager folosește HTTPS)
  - nu citește și nu afișează parolele de admin sau webhook-urile din configurația ARK
- Windows Update: la repornirea serverului avertizează dacă sunt servere ARK pornite

## 1.7.0 — 11.12.2026
- Aplicația nouă „Windows Update” (grupul Sistem):
  - verifică actualizările disponibile: KB, mărime, importanță, dacă cer repornire
  - instalează toate sau doar cele bifate (cu codul 2FA), cu stadiul afișat și rezultatul pe fiecare actualizare
  - ascunde actualizările nedorite; istoricul instalărilor
  - repornire acum, programată la o oră sau anulată
  - opțional: verificare zilnică și instalare automată într-o zi/oră aleasă, cu repornire doar dacă e nevoie
  - numărul de actualizări disponibile apare pe pictogramă

## 1.6.2 — 11.12.2026
- Baze de date mutată în grupul Web, alături de Site web

## 1.6.1 — 11.12.2026
- Pictogramele de pe desktop sunt grupate: Sistem, Securitate și rețea, Date (plus Site web și Setări separat)
- Un clic pe un grup deschide un panou cu aplicațiile lui; notificările apar și pe grup
- Meniul principal arată aplicațiile pe grupe
- Setări → General: poți reveni la pictogramele individuale

## 1.6.0 — 11.12.2026
- Aplicația nouă „Baze de date” (MariaDB):
  - instalare din panou, cu verificarea semnăturii; serverul acceptă conexiuni doar de pe server
  - sau conectare la o instalare MariaDB/MySQL existentă
  - pornire, oprire, stare, spațiul ocupat de fiecare bază
  - baze de date noi, cu utilizator dedicat și parolă generată
  - utilizatori și drepturi: complet, citire și scriere, doar citire
  - explorator de tabele și editor SQL (implicit doar citire; modificările se notează în Jurnal)
  - backup automat câte un fișier pentru fiecare bază, cu restaurare și descărcare
- Necesită pachetul Python „pymysql” (se instalează automat la actualizare)

## 1.5.2 — 11.12.2026
- Pictogramă nouă pentru manager: în fila browserului, pe pagina de autentificare și în Setări → Sistem
- Managerul poate fi adăugat pe ecranul telefonului ca aplicație, cu pictograma lui

## 1.5.1 — 11.12.2026
- Reparat: „Eroare PowerShell” la Erori de sistem când serverul nu are nicio eroare în ultimele 24 h
- Reparat: aceeași eroare falsă la alte comenzi (ex. oprirea serverului web deja oprit)
- Mesajele de eroare venite de la Windows sunt acum afișate clar, nu generic

## 1.5.0 — 11.12.2026
- Actualizare cu un clic din panou (Setări → Actualizări), din GitHub sau dintr-o arhivă .zip
- Revenire automată la versiunea anterioară dacă versiunea nouă nu pornește
- Copii de siguranță ale ultimelor 5 versiuni, cu revenire manuală

## 1.4.0 — 11.12.2026
- Aplicația Setări: aspect, utilizatori cu 2FA, acces, dosare, sistem

## 1.3.0 — 08.12.2026
- Aplicația Securitate: verificări Windows, blocare automată, sesiuni active
- Fișierele de sistem sunt ascunse și protejate în Fișiere

## 1.2.0 — 07.12.2026
- Site-ul eSurvey pe server, cu HTTPS automat și cereri de ofertă în panou

## 1.1.0 — 07.12.2026
- Interfață tip desktop

## 1.0.0 — 07.12.2026
- Prima versiune
