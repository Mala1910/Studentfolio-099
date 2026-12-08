# Deploy StudentFolio (free, PythonAnywhere)

PythonAnywhere keeps files on a permanent disk, so the SQLite database and uploaded certificates survive restarts. That makes it the easiest host for this project.

## 1. Account and upload
1. Sign up at https://www.pythonanywhere.com (free "Beginner" plan). Your site will be `https://USERNAME.pythonanywhere.com`.
2. **Files** tab -> **Upload a file** -> upload `studentfolio.zip`.
3. **Consoles** tab -> **Bash** console, then:
   ```
   unzip studentfolio.zip
   cd studentfolio
   pip install --user flask
   python seed.py                      # optional demo data
   python app.py create-admin you@example.com 'YourStrongPass123'
   ```

## 2. Create the web app
1. **Web** tab -> **Add a new web app** -> **Manual configuration** -> choose the Python version shown (3.10+).
2. **Code** section:
   - Source code: `/home/USERNAME/studentfolio`
   - Working directory: `/home/USERNAME/studentfolio`
3. Click the **WSGI configuration file** link, delete everything in it, and paste:
   ```python
   import os, sys
   path = '/home/USERNAME/studentfolio'
   if path not in sys.path:
       sys.path.insert(0, path)
   os.environ['HTTPS'] = '1'
   os.environ['SECRET_KEY'] = 'PASTE-A-LONG-RANDOM-STRING-HERE'
   from wsgi import application
   ```
   Replace `USERNAME` with your PythonAnywhere username.
4. **Static files** section: URL `/static/` -> Directory `/home/USERNAME/studentfolio/static`
5. Click the green **Reload** button, then open `https://USERNAME.pythonanywhere.com`.

## 3. Before real students use it
- Delete the demo logins (they are public in the README): sign in as admin and use only your own admin account, or skip `seed.py`.
- Keep `SECRET_KEY` private and never change it later (it would sign everyone out).
- Back up the `data/` folder regularly (`app.db` and `uploads/`).
- Free plan limits: one web app, and it must be reloaded/renewed from the Web tab every few months.

## Other hosts
- **Render / Railway / Fly.io**: start command `gunicorn wsgi:application`, add `gunicorn` to `requirements.txt`, set `HTTPS=1`, `SECRET_KEY`, and attach a **persistent disk** with `DATA_DIR` pointing to it. Without a disk, the database and certificates are erased on every deploy.
- **Your own VPS**: run `gunicorn -w 2 wsgi:application` behind Nginx with HTTPS (Let's Encrypt).
- **Same Wi-Fi only (no hosting)**: `set HOST=0.0.0.0` then `python app.py`, and students open `http://YOUR-PC-IP:5000`.
