# Pagina de autentificare comună

Aceeași în Server Manager, eSurvey Dosare, eSurvey AI Hub și ARK Manager. Se văd diferit doar pictograma și numele (și limba, la ARK Manager). `pasul-1.png` și `pasul-2.png` arată rezultatul.

**Fișiere**
- `static/autentificare.css`: se copiază neschimbat. Nu depinde de restul stilurilor. Toate clasele încep cu `auth`, iar `body` (sau un container pe tot ecranul) are clasa `auth-page`.
- `static/login.html` și `static/login.js`: modelul pentru pagină și pentru cei doi pași.

**Reguli**
1. Pictograma aplicației (`icon-512.png`), numele, câmpurile, mesajul de eroare și butonul. Niciun alt text: nici subtitlu, nici notă de subsol.
2. Pasul 1: utilizator și parolă, cu butonul „ochi”. Pasul 2, doar dacă parola e bună și contul are 2FA: numai codul, cu „Conectare” și „Înapoi”.
3. La pasul 1, serverul nu creează sesiune și nu șterge greșelile adunate. Parolele și codurile greșite se numără împreună, pe IP și pe cont.
4. Parola greșită și contul inexistent dau același mesaj, în același timp de răspuns.
5. În jurnal apar separat „parolă corectă, se așteaptă codul 2FA” și „cod 2FA greșit, după o parolă corectă”: arată că cineva știe parola.
