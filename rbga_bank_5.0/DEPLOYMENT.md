# RBGA Bank — Deployment Guide (Ubuntu EC2 + Gunicorn + Nginx)

This walks through deploying the Flask app on a fresh Ubuntu EC2 instance,
served by Gunicorn and reverse-proxied by Nginx, with MySQL as the database.

---

## 0. Prerequisites

- An AWS EC2 instance running **Ubuntu 22.04 LTS** (t2.micro is fine to start)
- Security group inbound rules: **22 (SSH)**, **80 (HTTP)**, **443 (HTTPS)** open
- A domain name pointed at the instance's public IP (optional, for HTTPS)

---

## 1. Connect to your instance

```bash
ssh -i your-key.pem ubuntu@<EC2_PUBLIC_IP>
```

---

## 2. Update system & install dependencies

```bash
sudo apt update && sudo apt upgrade -y
sudo apt install -y python3-pip python3-venv mysql-server nginx git
```

---

## 3. Secure & configure MySQL

```bash
sudo mysql_secure_installation
```

Answer the prompts (set a root password, remove anonymous users, disallow
remote root login, remove test database).

Log in and create the database:

```bash
sudo mysql -u root -p
```

```sql
CREATE DATABASE rbga_bank CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'rbga_user'@'localhost' IDENTIFIED BY 'STRONG_PASSWORD_HERE';
GRANT ALL PRIVILEGES ON rbga_bank.* TO 'rbga_user'@'localhost';
FLUSH PRIVILEGES;
EXIT;
```

Load the schema (core + v4.0 + v5.0 feature tables):

```bash
mysql -u rbga_user -p rbga_bank < schema.sql
mysql -u rbga_user -p rbga_bank < schema_v4.sql
mysql -u rbga_user -p rbga_bank < schema_v5.sql
```

---

## 4. Deploy the application code

```bash
cd /home/ubuntu
git clone <your-repo-url> rbga_bank   # or scp the project folder up
cd rbga_bank
```

Create a virtual environment and install dependencies:

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

Create your production `.env` file:

```bash
cp .env.example .env
nano .env
```

```
SECRET_KEY=generate-a-long-random-string-here
DB_HOST=localhost
DB_USER=rbga_user
DB_PASSWORD=STRONG_PASSWORD_HERE
DB_NAME=rbga_bank
```

Verify the database connection:

```bash
python test_db.py
```

You should see `✅ Connected to MySQL successfully.`

---

## 5. Test with Gunicorn directly

```bash
gunicorn -w 3 -b 0.0.0.0:8000 app:app
```

Visit `http://<EC2_PUBLIC_IP>:8000` to confirm the app loads, then `Ctrl+C` to stop.

---

## 6. Run Gunicorn as a systemd service

Create the service file:

```bash
sudo nano /etc/systemd/system/rbga_bank.service
```

```ini
[Unit]
Description=Gunicorn instance to serve RBGA Bank
After=network.target

[Service]
User=ubuntu
Group=www-data
WorkingDirectory=/home/ubuntu/rbga_bank
Environment="PATH=/home/ubuntu/rbga_bank/venv/bin"
EnvironmentFile=/home/ubuntu/rbga_bank/.env
ExecStart=/home/ubuntu/rbga_bank/venv/bin/gunicorn --workers 3 --bind unix:rbga_bank.sock -m 007 app:app

[Install]
WantedBy=multi-user.target
```

Start and enable it:

```bash
sudo systemctl start rbga_bank
sudo systemctl enable rbga_bank
sudo systemctl status rbga_bank
```

---

## 7. Configure Nginx as a reverse proxy

```bash
sudo nano /etc/nginx/sites-available/rbga_bank
```

```nginx
server {
    listen 80;
    server_name your-domain.com www.your-domain.com;

    client_max_body_size 6M;

    location / {
        include proxy_params;
        proxy_pass http://unix:/home/ubuntu/rbga_bank/rbga_bank.sock;
    }

    location /static/ {
        alias /home/ubuntu/rbga_bank/static/;
        expires 30d;
    }
}
```

Enable the site:

```bash
sudo ln -s /etc/nginx/sites-available/rbga_bank /etc/nginx/sites-enabled
sudo nginx -t
sudo systemctl restart nginx
```

---

## 8. Open the firewall (if using UFW)

```bash
sudo ufw allow 'Nginx Full'
sudo ufw allow OpenSSH
sudo ufw enable
```

---

## 9. Add HTTPS with Let's Encrypt (recommended)

```bash
sudo apt install -y certbot python3-certbot-nginx
sudo certbot --nginx -d your-domain.com -d www.your-domain.com
```

Certbot will automatically edit your Nginx config to redirect HTTP → HTTPS
and set up auto-renewal.

---

## 10. Verify everything

- Visit `https://your-domain.com` — homepage should load with full styling
- Register a test account, log in, view the dashboard
- Upload a sample KYC document and confirm it appears under `/upload`

---

## Updating the app later

```bash
cd /home/ubuntu/rbga_bank
git pull
source venv/bin/activate
pip install -r requirements.txt
sudo systemctl restart rbga_bank
```

## Useful commands

| Purpose                     | Command                                      |
|------------------------------|-----------------------------------------------|
| View Gunicorn logs           | `sudo journalctl -u rbga_bank -f`            |
| Restart app                  | `sudo systemctl restart rbga_bank`           |
| Restart Nginx                | `sudo systemctl restart nginx`               |
| Test Nginx config            | `sudo nginx -t`                              |
| Check MySQL status           | `sudo systemctl status mysql`                |
