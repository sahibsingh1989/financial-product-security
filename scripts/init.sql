-- Runs once on a fresh local Compose volume. The API does not receive the superuser password.
\getenv app_password MERIDIAN_PASSWORD
CREATE ROLE meridian LOGIN PASSWORD :'app_password';
CREATE DATABASE meridian OWNER meridian;
CREATE DATABASE meridian_test OWNER meridian;
