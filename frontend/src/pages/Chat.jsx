import { useEffect, useState } from 'react';
import { api, download, errorText } from '../api/client';
import { Button, Field, PageHeader } from '../components/ui';
import { useAuth } from '../context/AuthContext';
import './chat.css';

const roomPath = room => '/chat/' + room.kind + '/' + room.id + '/';

function Conversation({ room }) {
  const { user } = useAuth();
  const [recent, setRecent] = useState(null);
  const [older, setOlder] = useState([]);
  const [historyAvailable, setHistoryAvailable] = useState(true);
  const [error, setError] = useState('');
  const [sending, setSending] = useState(false);
  const [loadingOlder, setLoadingOlder] = useState(false);
  const path = roomPath(room);
  useEffect(() => {
    const controller = new AbortController();
    let timer;
    async function refresh() {
      try {
        const { data } = await api.get(path, { signal: controller.signal });
        if (!controller.signal.aborted) {
          setRecent(data);
          setError('');
        }
      } catch (failure) {
        if (!controller.signal.aborted) {
          setError(errorText(failure));
          if ([403, 404].includes(failure.response?.status)) {
            setRecent(null);
            setOlder([]);
          }
        }
      } finally {
        if (!controller.signal.aborted) timer = setTimeout(refresh, 5000);
      }
    }
    refresh();
    return () => { controller.abort(); clearTimeout(timer); };
  }, [path]);

  const messages = [...new Map([...older, ...(recent ?? [])].map(row => [row.id, row])).values()]
    .sort((a, b) => a.id - b.id);

  async function loadOlder() {
    setLoadingOlder(true);
    try {
      const { data } = await api.get(path, { params: { before: messages[0].id } });
      setOlder(current => [...data, ...current]);
      setHistoryAvailable(data.length === 50);
    } catch (failure) {
      setError(errorText(failure));
    } finally {
      setLoadingOlder(false);
    }
  }

  async function send(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const body = new FormData(form);
    if (!body.get('attachment')?.size) body.delete('attachment');
    if (!body.get('text').trim() && !body.has('attachment')) return;
    setSending(true);
    try {
      const { data } = await api.post(path, body);
      setRecent(current => [...(current ?? []), data]);
      form.reset();
      setError('');
    } catch (failure) {
      setError(errorText(failure));
    } finally {
      setSending(false);
    }
  }

  return <section className="panel chat-panel">
    <h2>{room.title}</h2>
    {room.kind !== 'batch' && <p>LMS admins can view direct conversations for moderation.</p>}
    {error && <p role="alert" className="error-text">{error}</p>}
    {historyAvailable && messages.length >= 50 &&
      <Button busy={loadingOlder} variant="secondary" onClick={loadOlder}>Load older messages</Button>}
    {recent === null && !error && <p>Loading messages…</p>}
    {recent && !messages.length && <p>No messages yet.</p>}
    <ol className="chat-messages" aria-label="Messages">
      {messages.map(message => <li key={message.id}>
        <strong>{message.sender_id === user.id ? 'You' : message.sender}</strong>
        <time dateTime={message.created_at}>{new Date(message.created_at).toLocaleString()}</time>
        {message.text && <p>{message.text}</p>}
        {message.attachment && <Button variant="secondary" onClick={() =>
          download(path + 'attachments/' + message.id + '/', message.attachment).catch(failure => setError(errorText(failure)))}>
          Download {message.attachment}
        </Button>}
      </li>)}
    </ol>
    {room.kind !== 'moderation' && recent !== null && <form className="chat-compose" onSubmit={send}>
      <Field label="Message"><textarea name="text" maxLength={4000} rows={3} disabled={sending} /></Field>
      <Field label="Attachment" hint="Up to 2 MB."><input type="file" name="attachment" disabled={sending} /></Field>
      <Button type="submit" busy={sending}>Send message</Button>
    </form>}
  </section>;
}

export default function Chat() {
  const [rooms, setRooms] = useState(null);
  const [selection, setSelection] = useState('');
  const [error, setError] = useState('');
  const room = rooms?.find(item => roomPath(item) === selection) ?? rooms?.[0];

  useEffect(() => {
    const controller = new AbortController();
    async function refresh() {
      try {
        const { data } = await api.get('/chat/', { signal: controller.signal });
        if (!controller.signal.aborted) {
          setRooms(data);
          setError('');
        }
      } catch (failure) {
        if (!controller.signal.aborted) setError(errorText(failure));
      }
    }
    refresh();
    const timer = setInterval(refresh, 15000);
    return () => { clearInterval(timer); controller.abort(); };
  }, []);

  return <div className="chat-page">
    <PageHeader title="Chat" />
    {error && <p role="alert" className="error-text">{error}</p>}
    {!rooms && !error && <p>Loading conversations…</p>}
    {rooms?.length === 0 && <p>Conversations appear here when you have access to an active batch.</p>}
    {room && <>
      <Field label="Conversation"><select value={roomPath(room)} onChange={event => setSelection(event.target.value)}>
        {rooms.map(item => <option key={roomPath(item)} value={roomPath(item)}>
          {{ batch: 'Batch', direct: 'Direct', moderation: 'Moderation' }[item.kind]} · {item.title}
        </option>)}
      </select></Field>
      <Conversation key={roomPath(room)} room={room} />
    </>}
  </div>;
}
