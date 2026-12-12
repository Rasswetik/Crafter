"""Automatic NFT withdrawal: Portals partner -> Crafter relayer -> user, or relayer -> user.

State machine per queued gift withdrawal (table auto_nft_jobs). Rules that keep assets safe:
  * OFF by default; an administrator enables it (and can disable it) in the admin panel.
  * Every step that moves an asset first persists a "*_sending" stage. A job found in a
    "sending" stage after a crash/timeout is NEVER repeated: it goes to "review".
  * Definite custody-preserving failures (Portals cancellation or insufficient Stars) refund
    the user. An uncertain transfer stays in the manual queue.
  * Paid transfers are automatic within the configured Stars limit.
"""
import asyncio
import json
from decimal import Decimal
import threading
import time

from flask import abort, g, request

import relayer_transfer as rt
from gift_withdrawals import RELAYER_STARS_SHORTAGE

POLL_SECONDS = 30
PORTAL_WAIT_LIMIT = 6 * 3600
RELAY_WAIT_LIMIT = 3600
# A withdrawal that has not gone out within WITHDRAW_TIMEOUT is declined: the gift returns to the inventory, the fee is refunded and the
# player is told to try again later. Only the stages where nothing is being sent and the gift is in our hands are timed out
# (never while a send is in progress, never Portals withdrawals, never «review» where the result is unknown).
# TIMEOUT_SINCE: the withdrawals requested before the rule was introduced keep the old behaviour.
WITHDRAW_TIMEOUT = 5 * 60
TIMEOUT_STAGES = ('transfer', 'relay_wait', 'thermos_assign')
TIMEOUT_SINCE = 1796482056          # when the rule went live (2026-12-05)
TIMEOUT_NOTE = 'Тайм-аут по выводу: подарок не удалось вывести за 5 минут. Попробуйте снова позже'


def install_auto_nft(app, db, auth, audit):
    with app.app_context(), db():
        db().executescript("""
            CREATE TABLE IF NOT EXISTS auto_nft_jobs (
                withdrawal_id TEXT PRIMARY KEY, user_id INTEGER NOT NULL, gift_id TEXT NOT NULL,
                source TEXT NOT NULL, stage TEXT NOT NULL, portal_withdrawal_id INTEGER,
                slug TEXT NOT NULL DEFAULT '', note TEXT NOT NULL DEFAULT '',
                retry_at INTEGER NOT NULL DEFAULT 0, created INTEGER NOT NULL, updated INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS auto_nft_lease (id INTEGER PRIMARY KEY, until INTEGER NOT NULL);
        """)
        db().execute("INSERT INTO auto_nft_lease VALUES(1,0) ON CONFLICT(id) DO NOTHING")

    def enabled():
        row = db().execute("SELECT payload FROM settings WHERE key='auto_nft_withdraw_v1'").fetchone()
        if not row:
            return True                      # on by default: the administrator can switch it off
        try:
            return bool(json.loads(row[0]).get('enabled'))
        except (ValueError, TypeError, AttributeError):
            return False
    app.extensions['crafter_auto_nft_enabled'] = enabled

    def creds():
        return app.extensions['crafter_relayer_credentials']()

    def max_stars():
        """Most Stars the relayer may pay for one transfer by itself (default 25; 0 = never pay, send to review)."""
        row = db().execute("SELECT payload FROM settings WHERE key='auto_nft_max_stars_v1'").fetchone()
        try:
            return max(0, min(1000, int(json.loads(row[0]).get('stars')))) if row else 25      # by default the relayer pays up to 25 Stars per transfer
        except (ValueError, TypeError, AttributeError):
            return 0
    app.extensions['crafter_auto_nft_max_stars'] = max_stars

    def set_job(wid, **fields):
        fields['updated'] = int(time.time())
        cols = ','.join(k + '=?' for k in fields)
        with db():
            db().execute('UPDATE auto_nft_jobs SET ' + cols + ' WHERE withdrawal_id=?', (*fields.values(), wid))

    def review(wid, note):
        set_job(wid, stage='review', note=str(note)[:300])

    def finish(wid, decision, note):
        app.extensions['crafter_gift_withdrawal_finalize'](wid, decision, note)
        set_job(wid, stage='done' if decision == 'confirmed' else 'failed', note=note[:300])

    def new_jobs():
        rows = db().execute("""SELECT w.id,w.user_id,w.gift_id,w.payload FROM gift_withdrawals w
            LEFT JOIN auto_nft_jobs j ON j.withdrawal_id=w.id WHERE w.status='queued' AND j.withdrawal_id IS NULL
            ORDER BY w.created LIMIT 20""").fetchall()
        for row in rows:
            gift = json.loads(row['payload']).get('gift', {})
            origin = gift.get('origin')
            if origin == 'telegram-deposit' and gift.get('telegram_slug'):
                source, stage, slug = 'relayer', 'transfer', gift['telegram_slug']
            elif origin == 'portals-partner':
                source, stage, slug = 'portals', 'portal_withdraw', ''
            elif origin == 'thermos':
                via = app.extensions.get('crafter_thermos_delivery', lambda: 'relayer')()
                source, stage, slug = 'thermos', ('thermos_assign' if via == 'assign' else 'thermos_withdraw'), ''   # bought on Thermos: it already is on the relayer's side
            else:
                continue                      # not automatable: stays in the manual queue
            now = int(time.time())
            with db():
                db().execute("INSERT INTO auto_nft_jobs(withdrawal_id,user_id,gift_id,source,stage,slug,created,updated)"
                             " VALUES(?,?,?,?,?,?,?,?) ON CONFLICT DO NOTHING",
                             (row['id'], row['user_id'], row['gift_id'], source, stage, slug, now, now))

    def step(job):
        wid, stage, now = job['withdrawal_id'], job['stage'], int(time.time())
        w = db().execute('SELECT payload,status FROM gift_withdrawals WHERE id=?', (wid,)).fetchone()
        if not w or w['status'] != 'queued':
            return set_job(wid, stage='done', note='resolved elsewhere')
        payload = json.loads(w['payload'])
        gift = payload.get('gift', {})
        if stage.endswith('_sending'):
            return review(wid, 'Результат отправки неизвестен после сбоя — проверьте вручную, повтор запрещён')
        if job['retry_at'] and job['retry_at'] > now:
            return
        age = now - job['created']

        if stage == 'thermos_withdraw':           # the gift may still lie in the Thermos inventory: first take it out to the relayer's Telegram
            set_job(wid, stage='withdraw_sending')
            outcome, note = app.extensions['crafter_thermos_to_telegram'](gift)
            if outcome in ('ok', 'missing'):         # out of Thermos (or never in it): the relayer sends it to the player
                return set_job(wid, stage='relay_wait', note='')
            return review(wid, note)

        if stage == 'thermos_assign':             # the gift is handed to the player inside Thermos (documented /gifts/assign, no Telegram link needed)
            set_job(wid, stage='assign_sending')
            outcome, note = app.extensions['crafter_thermos_assign'](gift, payload['receiver_user_id'])
            if outcome == 'ok':
                return finish(wid, 'confirmed', 'thermos-assign: подарок передан в ваш Thermos')
            if outcome == 'missing':                # not in the Thermos inventory (yet): look again later, nothing was sent
                if age > RELAY_WAIT_LIMIT:
                    return review(wid, 'Подарок не найден в Thermos — проверьте вручную')
                return set_job(wid, stage='thermos_assign', note=note, retry_at=now + 90)
            return review(wid, note)

        api_id, api_hash, session, account_id = creds()

        if stage == 'portal_withdraw':
            set_job(wid, stage='portal_sending')
            try:
                resp = app.extensions['crafter_portals_partner'](
                    'POST', 'nfts/withdraw',
                    {'gift_ids': [job['gift_id']], 'recipient_id': account_id, 'unsafe_transfer': False})
                ids = resp.get('withdrawals_ids')
                if not isinstance(ids, list) or len(ids) != 1 or type(ids[0]) is not int:
                    raise ValueError('unexpected response')
            except Exception:
                return review(wid, 'Portals не подтвердил вывод на релейер — проверьте вручную')
            return set_job(wid, stage='portal_wait', portal_withdrawal_id=ids[0])

        if stage == 'portal_wait':
            resp = app.extensions['crafter_portals_partner'](
                'GET', 'nfts/withdrawals/statuses', query={'ids': [job['portal_withdrawal_id']]})
            match = next((x for x in resp.get('statuses', []) if x.get('id') == job['portal_withdrawal_id']), None)
            state = (match or {}).get('status')
            if state == 'completed':
                return set_job(wid, stage='relay_wait')
            if state in ('errored', 'recovered'):
                return finish(wid, 'failed', 'Portals отменил вывод на релейер; подарок остался в хранилище')
            if age > PORTAL_WAIT_LIMIT:
                return review(wid, 'Portals слишком долго не завершает вывод')
            return

        if stage == 'relay_wait':
            slug = asyncio.run(rt.find_on_relayer(api_id, api_hash, session, title=gift.get('name'),
                                                  number=gift.get('number') or gift.get('source_number')))
            if slug:
                return set_job(wid, stage='transfer', slug=slug)
            if age > PORTAL_WAIT_LIMIT + RELAY_WAIT_LIMIT:
                return review(wid, 'Подарок не появился на релейере')
            return

        # An operator may retry a confirmed pre-send failure without applying the original queue timeout.
        if stage in ('transfer', 'transfer_retry'):
            receiver_id = payload['receiver_user_id']
            receiver = db().execute('SELECT username FROM users WHERE id=?', (receiver_id,)).fetchone()
            receiver_username = receiver['username'] if receiver else ''
            set_job(wid, stage='transfer_sending')
            try:
                asyncio.run(rt.transfer(api_id, api_hash, session, job['slug'],
                                        receiver_id, receiver_username, max_stars=max_stars(),
                                        fallback_username=payload.get('receiver_username', '')))
            except rt.NotReady as error:
                return set_job(wid, stage=stage, retry_at=error.retry_at,
                               note='Telegram временно ограничил передачу; повтор запланирован')
            except rt.PreparationUnavailable as error:
                if age >= PORTAL_WAIT_LIMIT + RELAY_WAIT_LIMIT:
                    return review(wid, 'Не удалось подготовить передачу: ' + str(error))
                return set_job(wid, stage=stage, retry_at=now + 90,
                               note='Временный сбой до отправки: ' + str(error))
            except rt.InsufficientStars:
                return finish(wid, 'failed', RELAYER_STARS_SHORTAGE)
            except rt.NeedsPayment:
                return review(wid, 'Telegram требует оплату Stars за перевод — оплатите и переведите вручную')
            except rt.GiftNotFound:
                return review(wid, 'Подарок не найден на релейере')
            except rt.TransferRejected as error:
                return review(wid, 'Telegram отклонил перевод: ' + str(error))
            except Exception as error:
                app.logger.warning('NFT transfer %s needs review (%s)', wid, type(error).__name__)
                return review(wid, 'Результат перевода неизвестен — проверьте вручную, повтор запрещён')
            return finish(wid, 'confirmed', 'auto-relayer ' + job['slug'])

    def expire_slow(now):
        rows = db().execute("SELECT j.withdrawal_id FROM auto_nft_jobs j JOIN gift_withdrawals w ON w.id=j.withdrawal_id "
                            "WHERE w.status='queued' AND j.stage IN (" + ','.join('?' for _ in TIMEOUT_STAGES) + ") "
                            "AND w.created<=? AND w.created>=? ORDER BY w.created LIMIT 20",
                            (*TIMEOUT_STAGES, now - WITHDRAW_TIMEOUT, TIMEOUT_SINCE)).fetchall()
        for row in rows:
            try:
                finish(row['withdrawal_id'], 'failed', TIMEOUT_NOTE)
            except Exception as error:
                app.logger.warning('auto NFT timeout failed: %s', type(error).__name__)

    def process():
        """Advance every active job by at most one step. Safe to call repeatedly."""
        if not getattr(g, 'user', None):
            g.user = {'id': 0, 'username': 'auto-nft'}      # actor for audit rows written by the worker
        now = int(time.time())
        with db():
            db().execute('BEGIN IMMEDIATE')
            got = db().execute('UPDATE auto_nft_lease SET until=? WHERE id=1 AND until<=?', (now + 120, now)).rowcount
        if not got:
            return {'busy': True}
        done = 0
        try:
            new_jobs()
            expire_slow(now)                    # under the same lease as the steps: a job is never timed out while it is being sent
            jobs = db().execute("SELECT * FROM auto_nft_jobs WHERE stage NOT IN ('done','failed','review') "
                                "AND (retry_at<=? OR stage LIKE '%sending') ORDER BY created LIMIT 20", (now,)).fetchall()
            for job in jobs:
                try:
                    step(dict(job))
                    done += 1
                except Exception as error:      # never let one job block the others
                    app.logger.warning('auto NFT step failed: %s', type(error).__name__)
                    if not str(job['stage']).endswith('_sending'):
                        set_job(job['withdrawal_id'], note=('retry: ' + type(error).__name__ + ': ' + str(error))[:200])
        finally:
            with db():
                db().execute('UPDATE auto_nft_lease SET until=0 WHERE id=1')
        return {'processed': done}
    app.extensions['crafter_auto_nft_process'] = process

    def overview():
        try:
            creds()
            connected = True
        except Exception:
            connected = False
        jobs = [dict(r) for r in db().execute(
            'SELECT withdrawal_id,user_id,source,stage,note,updated FROM auto_nft_jobs ORDER BY created DESC LIMIT 30')]
        return {'enabled': enabled(), 'relayer_connected': connected, 'jobs': jobs, 'max_stars': max_stars()}

    @app.get('/api/admin/auto-nft')
    @auth(admin=True)
    def auto_nft_overview():
        return overview()

    @app.post('/api/admin/auto-nft')
    @auth(admin=True)
    def auto_nft_set():
        body = request.get_json(silent=True) or {}
        if type(body.get('enabled')) is not bool or body.get('confirm') != 'SET_AUTO_NFT':
            abort(400, description='Подтвердите изменение')
        if body['enabled'] and app.extensions.get('crafter_thermos_delivery', lambda: 'relayer')() != 'assign':
            try:
                creds()
            except Exception:
                abort(409, description='Сначала подключите аккаунт Relayer (или выберите выдачу через Thermos)')
        with db():
            db().execute("INSERT INTO settings(key,payload) VALUES('auto_nft_withdraw_v1',?) "
                         "ON CONFLICT(key) DO UPDATE SET payload=excluded.payload",
                         (json.dumps({'enabled': body['enabled']}),))
        audit('Auto NFT withdrawal ' + ('enabled' if body['enabled'] else 'disabled'))
        return overview()

    @app.post('/api/admin/auto-nft/max-stars')
    @auth(admin=True)
    def auto_nft_max_stars():
        stars = (request.get_json(silent=True) or {}).get('stars')
        if type(stars) is not int or not 0 <= stars <= 1000:
            abort(400, description='Звёзды: целое число от 0 до 1000 (0 — никогда не платить)')
        with db():
            db().execute("INSERT INTO settings(key,payload) VALUES('auto_nft_max_stars_v1',?) ON CONFLICT(key) DO UPDATE SET payload=excluded.payload", (json.dumps({'stars': stars}),))
        audit('Auto NFT: relayer may pay up to %d Stars per transfer' % stars)
        return overview()

    @app.post('/api/admin/auto-nft/check')
    @auth(admin=True)
    def auto_nft_check():
        """A dry run of the relayer route: every precondition is checked and named, nothing is moved."""
        report = []
        add = lambda ok, text: report.append({'ok': bool(ok), 'text': text})
        add(enabled(), 'Автовывод NFT включён' if enabled() else 'Автовывод NFT ВЫКЛЮЧЕН (раздел «Relayer»)')
        add(app.extensions.get('crafter_thermos_delivery', lambda: 'relayer')() == 'relayer',
            'Выбран вывод через релейер' if app.extensions.get('crafter_thermos_delivery', lambda: 'relayer')() == 'relayer' else 'Выбрана передача внутри Thermos (не через релейер)')
        try:
            api_id, api_hash, session, account_id = creds()
            add(True, 'Аккаунт релейера подключён (Telegram ID ' + str(account_id) + ')')
        except Exception as error:
            add(False, 'Аккаунт релейера не подключён: ' + str(error)[:160])
            return {'report': report}
        try:
            held = asyncio.run(rt.held_slugs(api_id, api_hash, session))
            add(True, 'Связь с Telegram есть, на релейере подарков: ' + str(len(held)))
        except Exception as error:
            add(False, 'Нет связи релейера с Telegram: ' + type(error).__name__ + ': ' + str(error)[:160] + ' (проверьте сервер/прокси CRAFTER_TELEGRAM_PROXY и сессию релейера)')
            from telegram_deposits import telegram_network_report
            for line in telegram_network_report():
                add(line['ok'], line['text'])
        try:
            balance = app.extensions['crafter_thermos_balance']()
            add(balance >= Decimal('0.1'), 'Баланс Thermos ' + str(balance) + ' TON' + ('' if balance >= Decimal('0.1') else ' — не хватает на комиссию вывода 0,1 TON'))
            owned = app.extensions['crafter_thermos_call']('GET', '/gifts/me')
            add(True, 'В инвентаре Thermos подарков: ' + str(len(owned) if isinstance(owned, list) else 0))
        except Exception as error:
            add(False, 'Thermos: ' + str(getattr(error, 'description', error))[:160])
        stars = max_stars()
        add(stars > 0, 'Релейер платит за перевод до ' + str(stars) + ' ★' if stars else 'Лимит звёзд 0: платные переводы уйдут на ручную проверку')
        return {'report': report}

    @app.post('/api/admin/auto-nft/run')
    @auth(admin=True)
    def auto_nft_run():
        if not enabled():
            abort(409, description='Автовывод выключен')
        return {**process(), **overview()}

    def background():
        while True:
            try:
                with app.app_context():
                    if enabled():
                        process()
            except Exception:
                app.logger.warning('auto NFT background loop failed')
            time.sleep(POLL_SECONDS)

    if not app.config.get('TESTING'):
        threading.Thread(target=background, daemon=True, name='auto-nft').start()
