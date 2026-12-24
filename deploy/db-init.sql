-- Runs once, when the database volume is created. Change the password with ECOSITE_APP_PASSWORD in .env.
\getenv app_password ECOSITE_APP_PASSWORD
CREATE ROLE ecosite_app LOGIN PASSWORD :'app_password' NOSUPERUSER NOBYPASSRLS;
