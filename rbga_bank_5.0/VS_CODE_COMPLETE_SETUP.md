
1. Install Python 3.12
2. Install MySQL Server
3. Open rbga_bank folder in VS Code
4. Terminal:
   python -m venv venv
5. Activate:
   venv\Scripts\activate
6. Install dependencies:
   pip install -r requirements.txt
7. Create MySQL database:
   CREATE DATABASE rbga_bank;
8. Import schema (core + v4.0 + v5.0 feature tables):
   mysql -u root -p rbga_bank < schema.sql
   mysql -u root -p rbga_bank < schema_v4.sql
   mysql -u root -p rbga_bank < schema_v5.sql
   (or simply run `python migrate.py` after step 6 — it does all three
   and is safe to re-run)
9. Copy:
   .env.example -> .env
10. Configure DB credentials.
11. Run:
   python app.py
12. Open:
   http://127.0.0.1:5000

v5.0 notes:
- The RBGA AI Assistant, Smart Invest Hub, Eco Banking, Voice Banking, and
  Biometric quick-login all work out of the box with no extra API keys.
- Voice Banking (mic button on the Transfer page) needs Chrome or Edge,
  and only works on http://localhost or https:// — not on a plain http://
  LAN IP, due to browser microphone permission rules.
