# Yol Haritası
## v0

- [x] 1. In-memory CRUD (temel endpoint'ler)
- [x] 2. SQLAlchemy ile veritabanı (SQLite)
- [x] 3. Kullanıcılar, argon2 ile parola hash'leme ve JWT ile kimlik doğrulama
- [x] 4. Docker + PostgreSQL (Dockerfile, docker-compose; Alembic migration'ları)
- [x] 5. Testler (pytest, ownership, validation, 401 senaryoları)
- [x] 6. Basit web arayüzü (Jinja2 + vanilla JS)
- [x] 7. CI (GitHub Actions: ruff + pytest) ve README
- [ ] 8. Deploy (bir bulut servisine yayınlama)

## v1

- [x] CV yükleme (PDF; DOCX henüz yok)
- [x] Celery + RabbitMQ ile arka plan işleri (analiz kuyruğu, yeniden deneme, 202 akışı)
- [x] LLM ile CV ↔ ilan uyum analizi (skor, eşleşen/eksik beceriler, öneriler)
- [x] İlandan kural tabanlı beceri, deneyim ve seviye çıkarma, en çok istenen beceriler
- [x] Redis ile istatistik önbelleği ve kullanıcı başına saatlik analiz sınırı
- [x] CI'da Docker Compose duman testi
- [x] Embedding + pgvector ile ilan-CV eşleştirme (uyum skoru)
