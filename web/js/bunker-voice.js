"use strict";

/**
 * Голосовой чат друзей: звук идёт напрямую между устройствами (WebRTC),
 * сервер только передаёт приглашения к соединению.
 */

const SERVERS = [{ urls: "stun:stun.l.google.com:19302" }];

/** send(seat, data) — отправить служебное сообщение другому игроку. */
export function createVoice({ send }) {
    const peers = new Map();    // место → { link, audio, waiting }
    let stream = null;
    let you = 0;

    function close(seat) {
        const peer = peers.get(seat);
        if (!peer) return;
        peer.link.close();
        peer.audio.remove();
        peers.delete(seat);
    }

    function connect(seat) {
        const link = new RTCPeerConnection({ iceServers: SERVERS });
        const audio = document.createElement("audio");
        audio.autoplay = true;
        audio.dataset.seat = String(seat);
        document.body.append(audio);
        const peer = { link, audio, waiting: [] };
        peers.set(seat, peer);

        for (const track of stream.getTracks()) link.addTrack(track, stream);
        link.ontrack = (event) => {
            audio.srcObject = event.streams[0];
            audio.play().catch(() => { /* Звук начнётся после нажатия на экран. */ });
        };
        link.onicecandidate = (event) => {
            if (event.candidate) send(seat, JSON.stringify({ candidate: event.candidate }));
        };
        link.onconnectionstatechange = () => {
            if (link.connectionState === "failed") close(seat);
        };

        return peer;
    }

    async function offer(seat) {
        const { link } = connect(seat);
        await link.setLocalDescription(await link.createOffer());
        send(seat, JSON.stringify({ description: link.localDescription }));
    }

    async function receive(seat, data) {
        const message = JSON.parse(data);

        if (message.description?.type === "offer") {
            close(seat);
            const peer = connect(seat);
            await peer.link.setRemoteDescription(message.description);
            await peer.link.setLocalDescription(await peer.link.createAnswer());
            send(seat, JSON.stringify({ description: peer.link.localDescription }));
        } else if (message.description) {
            await peers.get(seat)?.link.setRemoteDescription(message.description);
        }

        const peer = peers.get(seat);
        if (!peer) return;
        if (message.candidate) peer.waiting.push(message.candidate);
        if (!peer.link.remoteDescription) return;
        for (const candidate of peer.waiting.splice(0)) await peer.link.addIceCandidate(candidate);
    }

    // Служебные сообщения разбираются по очереди, иначе соединение путается.
    let queue = Promise.resolve();
    const later = (work) => {
        queue = queue.then(work).catch(() => { /* Неудачное соединение повторится само. */ });
    };

    return {
        get on() {
            return Boolean(stream);
        },
        async start() {
            if (!navigator.mediaDevices?.getUserMedia || !window.RTCPeerConnection) {
                throw new Error("Это устройство или приложение не даёт доступ к голосу. Открой игру в браузере.");
            }
            try {
                stream = await navigator.mediaDevices.getUserMedia({ audio: true });
            } catch {
                throw new Error("Микрофон недоступен. Разреши доступ или открой игру в браузере.");
            }
        },
        stop() {
            for (const seat of [...peers.keys()]) close(seat);
            stream?.getTracks().forEach((track) => track.stop());
            stream = null;
        },
        /** Вызывается после каждого обмена с сервером. */
        sync(mySeat, players, signals) {
            you = mySeat;
            if (!stream) return;
            const talking = new Set(players.filter((player) => player.voice && !player.bot).map((player) => player.seat));

            for (const seat of [...peers.keys()]) if (!talking.has(seat)) close(seat);
            for (const signal of signals) later(() => receive(signal.from, signal.data));
            // Звонит тот, чей номер за столом меньше, чтобы не звонить вдвоём.
            for (const seat of talking) {
                if (you < seat && !peers.has(seat)) later(() => (peers.has(seat) ? null : offer(seat)));
            }
        }
    };
}
