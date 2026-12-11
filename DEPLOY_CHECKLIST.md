# Himyagiri Venture - Pre-Deploy Checklist

- [ ] Copy `.env.example` to `.env` and set a strong `SECRET_KEY` and `ADMIN_KEY`.
- [ ] Add `RAZORPAY_KEY_ID` and `RAZORPAY_KEY_SECRET` when enabling live Razorpay payments (leave blank to run local test bookings).
- [ ] Review `Procfile` and `render.yaml` before deploying to Render or Railway, and attach persistent storage or an external DB if bookings must survive container restarts.
- [ ] Run project check:
  `& "C:\Users\Sainath\AppData\Local\Python\pythoncore-3.15-64\python.exe" check_project.py`
- [ ] Run status report & unit tests:
  `& "C:\Users\Sainath\AppData\Local\Python\pythoncore-3.15-64\python.exe" summary_report.py`
  `& "C:\Users\Sainath\AppData\Local\Python\pythoncore-3.15-64\python.exe" -m unittest discover -s tests`
- [ ] Verify Gunicorn locally before pushing:
  `gunicorn app:app`
