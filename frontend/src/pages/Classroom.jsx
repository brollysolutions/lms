import { useEffect, useState } from 'react';
import { api, errorText } from '../api/client';
import { useAuth } from '../context/AuthContext';
import './classroom.css';

export default function Classroom() {
  const {user}=useAuth();
  const manage=['admin','trainer'].includes(user.role);
  const [batches,setBatches]=useState([]), [batchId,setBatchId]=useState(''), [videoId,setVideoId]=useState(null), [folder,setFolder]=useState(''), [busy,setBusy]=useState(false), [error,setError]=useState(''), [notice,setNotice]=useState(''), [loaded,setLoaded]=useState(false);
  const [videoLink,setVideoLink]=useState(''), [videoTitle,setVideoTitle]=useState('');
  const [showManagement,setShowManagement]=useState(false);
  const [courses,setCourses]=useState([]), [courseError,setCourseError]=useState('');
  useEffect(()=>{
    if(manage)return;
    let active=true;
    api.get('/lms/classroom/courses/').then(({data})=>{if(active)setCourses(data);})
      .catch(error=>{if(active)setCourseError(errorText(error));});
    return ()=>{active=false;};
  },[manage]);
  async function load(){const {data}=await api.get('/lms/classroom/');setBatches(data);setBatchId(old=>data.some(b=>String(b.id)===old)?old:String(data[0]?.id??''));setLoaded(true);}
  useEffect(()=>{let alive=true;const refresh=()=>load().catch(e=>{if(alive)setError(errorText(e));});refresh();const timer=setInterval(refresh,60000);return()=>{alive=false;clearInterval(timer);};},[]);
  const batch=batches.find(b=>String(b.id)===batchId);
  const current=batch?.recordings.find(r=>r.id===videoId)??batch?.recordings[0];
  const driveUrl=current?.preview_url.replace(/\/preview$/, '/view');
  useEffect(()=>{setFolder(batch?.folder_id??'');setVideoId(null);setVideoLink('');setVideoTitle('');},[batchId,batch?.folder_id]);
  async function action(fn,message){setBusy(true);setError('');setNotice('');try{await fn();await load();setNotice(message);}catch(e){setError(errorText(e));try{await load();}catch{}}finally{setBusy(false);}}
  const completed=batch?.recordings.filter(r=>r.completed).length??0;
  return <section className="lms-page"><header><h1>{manage?'Class recordings':'My classroom'}</h1><p>Batch-wise Zoom recordings, added by video link or automatically synchronized from Google Drive.</p></header>
    {error&&<p className="inline-error" role="alert">{error}</p>}{notice&&<p role="status">{notice}</p>}
    {!loaded&&!error&&<p>Loading classroom…</p>}{loaded&&!batches.length&&<p>No active batches are assigned to your account.</p>}
    {courseError&&<p role="alert">{courseError}</p>}
    {!!courses.length&&<section className="lms-panel" aria-label="Enrolled courses">
      <h2>My courses</h2>
      {courses.map(course=><details key={course.id}>
        <summary>{course.title}</summary>
        {course.description&&<p>{course.description}</p>}
        {course.topics.map(topic=><article key={topic.id}>
          <h3>{topic.title}</h3>
          {topic.description&&<p>{topic.description}</p>}
          {topic.learning_objectives&&<p>{topic.learning_objectives}</p>}
        </article>)}
      </details>)}
    </section>}
    {!!batches.length&&<><label>Choose batch<select value={batchId} onChange={e=>setBatchId(e.target.value)} disabled={busy}>{batches.map(b=><option key={b.id} value={b.id}>{b.course} — {b.title}</option>)}</select></label>
    {manage&&batch&&<nav className="lms-actions" aria-label="Recording views">
      <button type="button" aria-pressed={!showManagement} disabled={busy} onClick={()=>setShowManagement(false)}>Recording history</button>
      <button type="button" aria-pressed={showManagement} disabled={busy} onClick={()=>setShowManagement(true)}>Add videos</button>
    </nav>}
    {batch&&(!manage||!showManagement)&&<section className="lms-panel" aria-labelledby="batch-recordings-heading">
      <h2 id="batch-recordings-heading">Batch-wise recording history</h2>
      <p>{batch.course} &mdash; {batch.title} &mdash; {batch.recordings.length} {batch.recordings.length===1?'recording':'recordings'}</p>
      {!manage&&<div><label htmlFor="recording-progress">{completed} of {batch.recordings.length} recordings completed</label><progress id="recording-progress" max={Math.max(1,batch.recordings.length)} value={completed}/><small>Completion is self-reported.</small></div>}
      {current?<div className="lms-grid">
        <div className="lms-panel"><h2>{current.title}</h2><iframe key={current.id} src={current.preview_url} title={current.title} allow="autoplay; fullscreen" allowFullScreen referrerPolicy="no-referrer"/>
          {manage ? <p>Use a Google account that has access to this recording.</p> : <p>Sign in to Google Drive with your LMS email, <strong>{user.email}</strong>. Your instructor must share the recording with that email.</p>}
          <a href={driveUrl} target="_blank" rel="noreferrer">Open in Google Drive (new tab)</a>
          {manage&&current.manual&&<button disabled={busy} onClick={()=>{if(window.confirm('Remove this manual recording from LMS?'))action(()=>api.delete(`/lms/manual-recordings/${current.id}/`),'Recording removed.');}}>Remove manual recording</button>}{!manage&&<button disabled={busy} onClick={()=>action(()=>api.post(`/lms/recordings/${current.id}/completion/`,{completed:!current.completed}),current.completed?'Marked incomplete.':'Marked completed.')}>{current.completed?'Mark incomplete':'Mark as completed'}</button>}</div>
        <div className="lms-list">{batch.recordings.map(r=><button type="button" key={r.id} aria-pressed={r.id===current.id} onClick={()=>setVideoId(r.id)}>{r.completed?'✓ ':''}{r.title}<small>{manage?(r.manual?'Manual link · ':'Folder sync · '):null}{r.recorded_at?new Date(r.recorded_at).toLocaleDateString():''}</small></button>)}</div>
      </div>:<p>No recordings available for this batch yet.</p>}
    </section>}
    {manage&&showManagement&&batch&&<form className="lms-panel" onSubmit={e=>{e.preventDefault();action(async()=>{await api.post(`/lms/batches/${batch.id}/recordings/`,{url:videoLink,title:videoTitle});setVideoLink('');setVideoTitle('');},'Recording added.');}}><h2>Option 1 — Add individual video</h2><label>Class title<input required maxLength={500} value={videoTitle} onChange={e=>setVideoTitle(e.target.value)} disabled={busy}/></label><label>Google Drive video link<input type="url" required value={videoLink} onChange={e=>setVideoLink(e.target.value)} placeholder="https://drive.google.com/file/d/…/view" disabled={busy}/></label><p>No Google Drive API credentials required. Share the video with authorized viewers first.</p><button disabled={busy}>Add video</button></form>}
    {manage&&showManagement&&batch&&<form className="lms-panel" onSubmit={e=>{e.preventDefault();action(()=>api.put(`/lms/sources/${batch.id}/`,{folder}), 'Folder saved. The sync worker will import recordings automatically.');}}><h2>Option 2 — Connect Google Drive folder</h2><label>Folder link or ID<input required value={folder} onChange={e=>setFolder(e.target.value)} placeholder="https://drive.google.com/drive/folders/…" disabled={busy}/></label><p>Share the folder with the configured service account and authorized students. Direct video files are imported every five minutes.</p><div className="lms-actions"><button disabled={busy}>Save folder</button><button type="button" disabled={busy||!batch.folder_id} onClick={()=>action(()=>api.post(`/lms/sources/${batch.id}/`),'Synchronization complete.')}>Sync now</button><button type="button" disabled={busy||!batch.folder_id} onClick={()=>{if(window.confirm('Disconnect this folder and remove its synced recording history? Manually added recordings will remain.'))action(()=>api.delete(`/lms/sources/${batch.id}/`),'Folder disconnected.');}}>Disconnect</button></div><p>Last successful sync: {batch.last_synced?new Date(batch.last_synced).toLocaleString():'Not yet synchronized'}</p>{batch.sync_error&&<p role="alert">{batch.sync_error}</p>}</form>}
    </>}
  </section>;
}
