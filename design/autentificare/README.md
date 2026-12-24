# Pagina de autentificare comună

Aceeași în Server Manager, eSurvey Dosare, eSurvey AI Hub și ARK Manager. Se văd diferit doar pictograma și numele (și limba, la ARK Manager). `autentificare.png` arată rezultatul.

**Fișiere**
- `static/autentificare.css`: se copiază neschimbat. Nu depinde de restul stilurilor. Toate clasele încep cu `auth`, iar `body` (sau un container pe tot ecranul) are clasa `auth-page`.
- `static/login.html` și `static/login.js`: modelul paginii.

**Reguli**
1. Pictograma aplicației (`icon-512.png`), numele, câmpurile, mesajul de eroare și butonul. Niciun alt text: nici subtitlu, nici notă de subsol.
2. Utilizatorul, parola și codul 2FA sunt pe aceeași pagină și se trimit împreună. Câmpul codului arată ca celelalte două, fără clasă proprie.
3. Răspunsul nu spune care dintre ele e greșit și nici dacă contul există: „Utilizator, parolă sau cod 2FA greșit.” Un cod lipsă e o încercare greșită ca oricare alta.
4. Jurnalul, văzut doar de administrator, poate nota separat „cod 2FA greșit, după o parolă corectă”: arată că cineva știe parola.
