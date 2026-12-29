# Mettre FootIQ en ligne sur Oracle Cloud

Compte environ 1 h 30 la première fois. Les commandes marquées **PC** se tapent sur ton
ordinateur (Git Bash), celles marquées **serveur** dans la session SSH.

Ce qui tournera sur le serveur :

| Service | Rôle | Exposé sur Internet |
|---|---|---|
| `web` (Caddy) | HTTPS automatique, site compilé, transmet `/api` au backend | oui : 80 et 443 |
| `backend` (FastAPI) | données, analyses, assistant (1 question / visiteur / jour) | non |
| `db` (PostgreSQL) | base de données | non |

---

## 1. Créer le serveur

1. Crée ton compte sur **cloud.oracle.com**. Choisis bien la *home region* (Paris ou
   Francfort) : elle ne peut plus être changée.
2. **PC** : crée une clé SSH si tu n'en as pas.
   ```bash
   ssh-keygen -t ed25519 -f ~/.ssh/oracle_footiq
   ```
3. Dans la console : **Compute → Instances → Create instance**.
   - *Image* : **Canonical Ubuntu 24.04**.
   - *Shape* : **Ampere → VM.Standard.A1.Flex** (offre *Always Free*), **1 OCPU et 6 Go**
     de mémoire, ou 2 OCPU et 12 Go si la capacité est disponible. Depuis le passage à dbt,
     le backend occupe environ 0,8 Go et PostgreSQL quelques centaines de Mo : 6 Go suffisent
     largement. Oracle peut arrêter un serveur gratuit « inactif » (processeur, réseau **et**
     mémoire sous 20 % pendant 7 jours) : un arrêt n'efface rien, il suffit de le redémarrer.
   - *Networking* : laisse créer un réseau (VCN) avec un sous-réseau **public** et une
     **adresse IPv4 publique**.
   - *SSH keys* : colle le contenu de `~/.ssh/oracle_footiq.pub`.
   - *Boot volume* : **100 Go**.
   - *Show advanced options → Management → Paste cloud-init script* : colle le contenu de
     `deploy/cloud-init.yaml`. Il fait seul le pare-feu Ubuntu (étape 2, point 3), Docker
     (étape 3), le clonage du code (étape 5) et la sauvegarde nocturne (étape 9).
     Sur le serveur, `cloud-init status --wait` attend la fin ; le détail est dans
     `~/footiq-setup.log`.
   - Si le message « Out of capacity » s'affiche, change de *Availability domain* ou réessaie
     plus tard : les serveurs ARM gratuits sont très demandés.
4. Note l'**adresse IP publique** de l'instance.

## 2. Ouvrir les ports 80 et 443

Deux pare-feux à ouvrir : celui d'Oracle et celui d'Ubuntu.

1. **Console Oracle** : *Networking → Virtual cloud networks → ton VCN → Security Lists →
   Default Security List → Add Ingress Rules* :
   - Source `0.0.0.0/0`, protocole TCP, port **80** ;
   - Source `0.0.0.0/0`, protocole TCP, port **443** ;
   - (facultatif) Source `0.0.0.0/0`, protocole UDP, port **443** (HTTP/3).
2. **PC** : connecte-toi au serveur.
   ```bash
   ssh -i ~/.ssh/oracle_footiq ubuntu@ADRESSE_IP
   ```
3. **serveur** : ouvre les ports dans le pare-feu d'Ubuntu (les images Oracle bloquent tout
   sauf SSH par défaut).
   ```bash
   sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 80 -j ACCEPT
   sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 443 -j ACCEPT
   sudo iptables -I INPUT 6 -m state --state NEW -p udp --dport 443 -j ACCEPT
   sudo netfilter-persistent save
   ```

## 3. Installer Docker

**serveur** :
```bash
sudo apt update && sudo apt -y upgrade
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker ubuntu
sudo timedatectl set-timezone Europe/Paris
exit
```
Reconnecte-toi en SSH (le groupe `docker` est pris en compte à la reconnexion), puis vérifie :
```bash
docker run --rm hello-world
```

## 4. Nom de domaine

1. Achète un domaine (environ 10 €/an : OVH, Gandi, Cloudflare Registrar…) ou prends un
   sous-domaine gratuit (DuckDNS) pour commencer.
2. Crée un enregistrement DNS **A** : `ton-domaine.fr` → `ADRESSE_IP`
   (et `www` si tu veux, vers la même adresse).
3. Si ton DNS est chez **Cloudflare**, laisse d'abord le nuage **gris** (*DNS only*) :
   Caddy doit joindre Let's Encrypt directement pour obtenir le certificat. Tu pourras passer
   au nuage orange ensuite (étape 10).

## 5. Envoyer le code

Le code est sur GitHub (dépôt public, le `.gitignore` exclut `.env`, `node_modules`, `dist`).

**serveur** :
```bash
git clone https://github.com/alexandrerabouin-git/footiq.git ~/AR_DataBall
```
Si le dépôt devient privé un jour, il faudra une *deploy key* en lecture seule
(*Settings → Deploy keys*) et cloner en SSH (`git@github.com:…`).

## 6. Les secrets (`backend/.env`)

Le fichier `.env` ne passe **jamais** par GitHub : on le copie directement.

1. **PC** :
   ```bash
   scp -i ~/.ssh/oracle_footiq backend/.env ubuntu@ADRESSE_IP:~/AR_DataBall/backend/.env
   ```
2. **serveur** : ajoute les réglages de production à la fin du fichier.
   ```bash
   cd ~/AR_DataBall
   chmod 600 backend/.env
   echo "DOMAIN=ton-domaine.fr" >> backend/.env
   echo "ASSISTANT_DAILY_LIMIT=1" >> backend/.env
   echo "ASSISTANT_BYPASS_KEY=$(openssl rand -hex 16)" >> backend/.env
   grep ASSISTANT_BYPASS_KEY backend/.env     # note cette clé : c'est ta clé de démo
   ```

## 7. Copier la base de données

Pour ne pas tout re-télécharger depuis les API, on copie ta base locale.

1. **PC** (Docker Desktop lancé, à la racine du projet) :
   ```bash
   docker compose --env-file backend/.env exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc -f /tmp/footiq.dump'
   docker compose --env-file backend/.env cp db:/tmp/footiq.dump ./footiq.dump
   scp -i ~/.ssh/oracle_footiq footiq.dump ubuntu@ADRESSE_IP:~/footiq.dump
   ```
   (Utilise Git Bash : dans PowerShell, une redirection `>` abîmerait le fichier.)
2. **serveur** :
   ```bash
   cd ~/AR_DataBall
   sh deploy/restore.sh ~/footiq.dump
   ```
3. **PC** : supprime `footiq.dump` une fois la restauration faite (il contient toutes les
   données).

## 8. Lancer le site

**serveur** :
```bash
cd ~/AR_DataBall
docker compose --env-file backend/.env -f docker-compose.yml -f docker-compose.prod.yml up -d --build
```
La première construction prend quelques minutes. Suis le démarrage :
```bash
docker compose --env-file backend/.env -f docker-compose.yml -f docker-compose.prod.yml logs -f web backend
```
Quand Caddy affiche `certificate obtained successfully`, ouvre **https://ton-domaine.fr**.
La toute première page met environ une minute à charger, le temps que le backend calcule
les analyses ; ensuite tout est instantané.

**Ta clé de démo** : ouvre une fois `https://ton-domaine.fr/?cle=TA_CLE` dans ton navigateur.
L'assistant n'y est plus limité, et la clé disparaît aussitôt de l'adresse.
`?cle=off` la retire.

## 9. Sauvegardes et mises à jour

**Sauvegarde automatique chaque nuit** (14 jours gardés dans `~/backups`), **serveur** :
```bash
crontab -e
```
et ajoute la ligne :
```
0 3 * * * sh /home/ubuntu/AR_DataBall/deploy/backup.sh >> /home/ubuntu/backups/backup.log 2>&1
```

**Publier une nouvelle version** :
- **PC** : `git add . && git commit -m "…" && git push`
- **serveur** : `sh ~/AR_DataBall/deploy/update.sh`

La mise à jour hebdomadaire des données (mardi 9 h) tourne toute seule dans le backend.

## 10. (Facultatif) Cloudflare devant le site

Une fois le site en HTTPS : dans Cloudflare, passe l'enregistrement DNS au nuage **orange**,
et règle *SSL/TLS → Overview* sur **Full (strict)**. Tu gagnes le cache mondial et la
protection anti-DDoS. Caddy continue de renouveler son certificat tout seul.

---

## En cas de problème

| Symptôme | Piste |
|---|---|
| Le site ne répond pas du tout | Ports 80/443 : vérifie la *Security List* **et** les règles `iptables` (étape 2). |
| Erreur de certificat dans les logs de `web` | Le DNS ne pointe pas encore vers le serveur, ou le nuage Cloudflare est orange : attends la propagation, passe en gris. |
| « Les données ne sont pas disponibles » | La base est vide : refais l'étape 7. `docker compose … logs backend` pour le détail. |
| Le serveur rame | `docker stats` : le backend utilise environ 0,8 Go. Après une synchronisation, dbt reconstruit les tables d'analyse pendant 1 à 2 minutes (`docker compose … logs backend \| grep dbt`). |
| Relancer un service | `docker compose --env-file backend/.env -f docker-compose.yml -f docker-compose.prod.yml restart backend` |
