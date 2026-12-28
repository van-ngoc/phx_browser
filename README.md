# Phoenix Browser (`phx_browser`)

Navigateur web léger écrit en `phoenix-lang` (`.phx`), conçu autour d'une architecture **zéro-GC** déterministe et d'un ensemble complet de pages système locales (`phx://`).

## Compilation et tests
```sh
chmod +x install.sh

./install.sh

chmod +x build.sh package.sh verify_release.sh release.sh


./build.sh

Lancement :

./build/phx_browser


## Packaging
```sh
./phx_browser/package.sh
./phx_browser/verify_release.sh
```

### YouTube dans un onglet

Saisir `youtube` ou une adresse YouTube ouvre le site dans la zone de contenu.
La vue utilise X11 ou XWayland, WebKitGTK 4.1, GTK 3 et les modules Python
GI et Xlib. Sous Debian, les paquets correspondants sont `gir1.2-webkit2-4.1`,
`gir1.2-gtk-3.0`, `python3-gi` et `python3-xlib`. La session WebKit est
éphémère. Le son est coupé quand la vue est masquée.

### Mots de passe et remplissage

Le menu Paramètres ouvre les gestionnaires du trousseau système via GTK 3 et
Secret Service (sous Debian, `gir1.2-secret-1` et un service de trousseau).
Les options sont propres à la session. Les fiches ajoutées au trousseau persistent.
Sur une page HTTPS de WebKit, activez le remplissage puis ouvrez le menu
contextuel dans le champ souhaité. Pour un identifiant, utilisez le champ
de mot de passe. Phoenix demande confirmation du site avant de remplir les
champs compatibles et ne soumet pas le formulaire. Les fiches de paiement
ne contiennent que le titulaire, l'expiration et les quatre derniers chiffres.

Tests avec un trousseau simulé depuis ce répertoire : `python3 -m unittest test_form_vault`.
# phx_browser
