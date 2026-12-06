const $=id=>document.getElementById(id);let channels=[],styles=[],schedule=[],apiPools=[],allIdolWatchers=[],driveStatus={connected:false},active=null,config={};
async function api(path,opts={}){let r=await fetch('/studio-api'+path,{headers:{'Content-Type':'application/json'},...opts});let d=await r.json().catch(()=>({detail:'Unexpected server response'}));if(!r.ok)throw Error(d.detail||'Request failed');return d}
function toast(s){let t=$('toast');t.textContent=s;t.classList.add('show');setTimeout(()=>t.classList.remove('show'),3400)}function esc(s=''){return String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}
function getChannelYtStudioUrl(ch){
  const target=ch||active||(channels&&channels.length?channels[0]:null);
  if(!target) return 'https://studio.youtube.com';
  let ytid=(target.yt_channel_id||'').trim();
  if(!ytid && target.url){
    const m=String(target.url).match(/youtube\.com\/channel\/([A-Za-z0-9_-]+)/);
    if(m) ytid=m[1];
  }
  return ytid?`https://studio.youtube.com/channel/${encodeURIComponent(ytid)}`:'https://studio.youtube.com';
}
function nav(p){document.querySelectorAll('.page').forEach(x=>x.classList.remove('active'));$('page-'+p)?.classList.add('active');document.querySelectorAll('.nav[data-page]').forEach(x=>x.classList.toggle('active',x.dataset.page===p));let names={overview:'Overview',channels:'My channels',channel:'Channel workspace',discovery:'Topic discovery',pipeline:'Clipping studio',styles:'Style profiles',schedule:'Publishing queue',integrations:'Integrations',settings:'Settings'};$('page-title').textContent=names[p]||p;if(p==='channels')renderChannels();if(p==='overview')renderOverview();if(p==='styles')renderStyles();if(p==='schedule')renderSchedule();if(p==='discovery')fillDiscovery();if(p==='integrations')renderIntegrations()}
document.querySelectorAll('.nav[data-page]').forEach(b=>b.onclick=()=>nav(b.dataset.page));document.querySelectorAll('[data-goto]').forEach(b=>b.onclick=()=>nav(b.dataset.goto));document.querySelectorAll('[data-page-jump]').forEach(b=>b.onclick=()=>nav(b.dataset.pageJump));$('refresh').onclick=()=>loadAll().then(()=>toast('Workspace refreshed'));

function dayPillsHtml(c){
  const days=(c.drive_days&&c.drive_days.days)||[];
  if(!days.length) return '';
  return `<div style="display:flex;gap:4px;margin-top:10px;flex-wrap:wrap">${days.map(d=>{
    const bg=d.count>=3?'#183b37':d.is_next_storage?'#33284f':'#1a2135';
    const col=d.count>=3?'#78dfb6':d.is_next_storage?'#c3a3ff':'#78849d';
    return `<span title="Day ${d.day}: ${d.count}/3 clips" style="background:${bg};color:${col};border-radius:4px;padding:2px 6px;font-size:9px;font-weight:700">D${d.day}:${d.count}/3</span>`;
  }).join('')}</div>`;
}

function avatarHtml(c, size=36){
  if(c.avatar_url){
    return `<img src="${esc(c.avatar_url)}" alt="" style="width:${size}px;height:${size}px;border-radius:10px;object-fit:cover;flex-shrink:0;border:1px solid rgba(255,255,255,.15)">`;
  }
  return `<div class="channel-avatar" style="width:${size}px;height:${size}px">${esc((c.name||'Y').slice(0,1).toUpperCase())}</div>`;
}

function channelCard(c){
  const poolTag=c.api_pool&&c.api_pool.pool_name?`<span class="tag" style="background:#1c344d;color:#73dcef">🔑 ${esc(c.api_pool.pool_name)}</span>`:`<span class="tag" style="background:#4a202d;color:#ff9baa">No API Pool</span>`;
  const idolCount=c.idol_watchers_count||0;
  const idolTag=`<span class="tag" style="background:${idolCount>0?'#1f3a36':'#252a3d'};color:${idolCount>0?'#78dfb6':'#9aa4bf'}">🎮 ${idolCount} Idol${idolCount===1?'':'s'}</span>`;
  const ownerTag=c.owner_email?`<span class="tag" style="background:#262145;color:#c3a3ff">📧 ${esc(c.owner_email)}</span>`:'';
  const subline=c.handle?`${esc(c.handle)} · ${esc(c.url)}`:esc(c.url);
  return `<article class="channel-card" data-open="${esc(c.id)}">
    <div class="channel-top">
      ${avatarHtml(c, 38)}
      <div class="channel-title"><b>${esc(c.name)}</b><small>${subline}</small></div>
      <div style="display:flex;gap:6px;flex-shrink:0">
        <button type="button" class="btn secondary" data-add-idol-card="${esc(c.id)}" title="Input Idol Streamer channel link" style="padding:7px 9px;font-size:10px">🎮 ＋ Idol</button>
        <button type="button" class="btn primary" data-play-channel="${esc(c.id)}" title="Auto-discover & generate 3 videos/link" style="padding:7px 11px;font-size:11px">▶ Play</button>
      </div>
    </div>
    <div style="margin-top:6px">${c.channel_verified?'<span class="tag" style="background:#183b37;color:#78dfb6">🟢 Verified</span>':'<span class="tag" style="background:#4a202d;color:#ff9baa">🔴 Unverified</span>'}${ownerTag}${poolTag}${idolTag}<span class="tag muted">+${c.stagger_offset_min||0}m EST</span>${(c.keywords||[]).slice(0,2).map(k=>`<span class="tag">${esc(k)}</span>`).join('')}</div>
    ${dayPillsHtml(c)}
    <div class="channel-metrics"><div><b>Day ${(c.drive_days&&c.drive_days.storage_day_pointer)||1}</b><small>Next Drive save</small></div><div><b>${c.used_count||0}</b><small>Links clipped</small></div></div>
  </article>`;
}

function bindOpen(){
  document.querySelectorAll('[data-open]').forEach(x=>x.onclick=(e)=>{
    if(e.target.closest('[data-play-channel]')||e.target.closest('[data-add-idol-card]')) return;
    openChannel(x.dataset.open);
  });
  document.querySelectorAll('[data-play-channel]').forEach(b=>b.onclick=(e)=>{
    e.stopPropagation();
    const ch=channels.find(x=>x.id===b.dataset.playChannel);
    if(ch) openChannelPlayModal(ch);
  });
  document.querySelectorAll('[data-add-idol-card]').forEach(b=>b.onclick=(e)=>{
    e.stopPropagation();
    openAddIdolWatcherModal(b.dataset.addIdolCard);
  });
}

async function loadAll(){
  let [a,b,c,p,dr,iw]=await Promise.all([api('/channels'),api('/styles'),api('/schedule'),api('/api-pools'),api('/drive/status'),api('/idol-watchers')]);
  channels=a.channels;styles=b.styles;schedule=c.items;apiPools=p.pools||[];driveStatus=dr;allIdolWatchers=iw.watchers||[];
  config=await api('/config');
  renderOverview();
  $('nav-count').textContent=channels.length;
  if($('nav-pool-count')) $('nav-pool-count').textContent=apiPools.length;
  updateDriveIndicators();
}

function updateDriveIndicators(){
  const connected=!!driveStatus.connected;
  $('drive-state').textContent=connected?(driveStatus.account_email||'Connected'):'Not connected';
  $('metric-drive').textContent=connected?'Connected':'Off';
  const banner=$('drive-alert-banner');
  if(banner) banner.classList.toggle('hidden',connected);
  const mp=$('btn-master-play');
  if(mp) mp.classList.toggle('hidden',channels.length===0);
}

function renderOverviewIdolWatchers(){
  const box=$('overview-idol-watchers');
  if(!box) return;
  if(!allIdolWatchers.length){
    box.innerHTML=`<div class="empty">No Idol Streamer channel link added yet. Click <b>"🎮 ＋ Add Idol Streamer"</b> to paste your Idol's YouTube link and auto-clip their Live Games &amp; recent gaming uploads.</div>`;
    return;
  }
  box.innerHTML=allIdolWatchers.map(w=>`
    <div style="display:flex;justify-content:space-between;align-items:center;padding:10px 12px;border:1px solid #252d43;border-radius:8px;background:#0e1422;gap:10px;flex-wrap:wrap">
      <div>
        <b>🎮 ${esc(w.idol_name||w.idol_url)}</b>
        <span class="tag" style="background:#1c344d;color:#73dcef">${w.watch_mode==='live_game_only'?'Live Game Only':'Live Game + Recent Uploads'} (${w.recency_days}d)</span>
        <span class="tag muted">→ ${esc(w.channel_name||'Channel')}</span>
        <div class="muted-text">${esc(w.last_status||'Watching for Live Game & Recent Uploads')}</div>
      </div>
      <div style="display:flex;gap:8px">
        <button class="btn secondary" data-ov-poll-idol="${esc(w.id)}">⟳ Check &amp; Clip Now</button>
        <button class="btn secondary" data-ov-del-idol="${esc(w.id)}" style="color:#ff9baa">Remove</button>
      </div>
    </div>
  `).join('');
  document.querySelectorAll('[data-ov-poll-idol]').forEach(b=>b.onclick=async()=>{
    toast('Checking Idol channel for Live Game & recent gaming uploads...');
    try{
      const r=await api(`/idol-watchers/${b.dataset.ovPollIdol}/poll-now`,{method:'POST',body:JSON.stringify({max_new_links:1})});
      toast(r.status);
      await loadAll();
    }catch(e){toast(e.message)}
  });
  document.querySelectorAll('[data-ov-del-idol]').forEach(b=>b.onclick=async()=>{
    await api(`/idol-watchers/${b.dataset.ovDelIdol}`,{method:'DELETE'});
    await loadAll();
    toast('Idol watcher removed');
  });
}


let livePollTimer=null,liveClockTimer=null,liveState={active:false,progress_percent:0,current_point:0,point_label:'Point 00 / 05 · Ready',elapsed_seconds:0,stage_timings:{},status_message:'',channel_name:''},liveClientStartMs=0,liveServerOffsetSec=0;

function renderLiveTracker(st){
  if(!st) return;
  liveState=st;
  const pct=Math.max(0,Math.min(100,Number(st.progress_percent||0)));
  const pt=Number(st.current_point||0);
  const fill=$('tracker-bar-fill');
  if(fill) fill.style.width=pct+'%';
  if($('tracker-percent')) $('tracker-percent').textContent=pct+'%';
  if($('tracker-point-badge')){
    const ptStr=pt>0?`Point ${String(pt).padStart(2,'0')} / 05`:'Point 00 / 05';
    const shortLbl=(st.point_label||'Ready').replace(/^Point \d+\s*·\s*/,'');
    $('tracker-point-badge').textContent=`${ptStr} · ${shortLbl}`;
  }
  if($('tracker-point-detail')&&st.status_message){
    $('tracker-point-detail').textContent=st.status_message;
  }
  if($('tracker-channel-tag')){
    $('tracker-channel-tag').textContent=st.channel_name?`${st.channel_name} · ${st.stage||'idle'}`:(st.stage||'idle');
  }
  const secVal=st.active?(liveServerOffsetSec+Math.max(0,(Date.now()-liveClientStartMs)/1000)):Number(st.elapsed_seconds||0);
  if($('tracker-seconds')) $('tracker-seconds').textContent=secVal.toFixed(1)+'s';

  const timings=st.stage_timings||{};
  ['01','02','03','04','05'].forEach(k=>{
    const el=$('t-pt-'+k);
    if(el) el.textContent=Number(timings[k]||0).toFixed(2)+'s';
  });

  document.querySelectorAll('#overview-workflow-steps .wf-step').forEach(step=>{
    const sp=Number(step.dataset.wfPoint||0);
    step.classList.toggle('is-active',st.active&&sp===pt);
    step.classList.toggle('is-done',(!st.active&&st.stage==='completed'&&sp<=5)||(pt>0&&sp<pt));
  });

  const runBtn=$('btn-overview-track-run');
  if(runBtn){
    runBtn.disabled=!!st.active;
    runBtn.textContent=st.active?`⚡ Running (${pct}%)...`:'▶ Run & Track Pipeline';
  }
  if(Array.isArray(st.rows)){
    renderProcessingRowsTable(st.rows);
  }
}

function stopLiveTrackerPolling(){
  if(livePollTimer){clearInterval(livePollTimer);livePollTimer=null}
  if(liveClockTimer){clearInterval(liveClockTimer);liveClockTimer=null}
}

function startLiveTrackerPolling(){
  if(!liveClockTimer){
    liveClientStartMs=Date.now();
    liveClockTimer=setInterval(()=>{
      if(!liveState.active) return;
      const s=liveServerOffsetSec+Math.max(0,(Date.now()-liveClientStartMs)/1000);
      if($('tracker-seconds')) $('tracker-seconds').textContent=s.toFixed(1)+'s';
    },100);
  }
  if(!livePollTimer){
    livePollTimer=setInterval(async()=>{
      try{
        const st=await api('/pipeline/live-status');
        liveServerOffsetSec=Number(st.elapsed_seconds||0);
        liveClientStartMs=Date.now();
        renderLiveTracker(st);
        if(!st.active){
          stopLiveTrackerPolling();
          await loadAll();
        }
      }catch{}
    },800);
  }
}

async function syncLivePipelineStatus(){
  try{
    const st=await api('/pipeline/live-status');
    liveServerOffsetSec=Number(st.elapsed_seconds||0);
    liveClientStartMs=Date.now();
    renderLiveTracker(st);
    if(st.active) startLiveTrackerPolling();
  }catch{}
}

async function runOverviewTrackedPipeline(){
  if(!channels.length){
    toast('Add a YouTube channel first!');
    addChannel();
    return;
  }
  if(!driveStatus.connected){
    toast('Connect Google Drive first!');
    openConnectDriveModal();
    return;
  }
  const targetCh=active||channels[0];
  liveServerOffsetSec=0;
  liveClientStartMs=Date.now();
  renderLiveTracker({
    active:true,
    progress_percent:5,
    current_point:1,
    point_label:'Point 01 · Watch Idol / Discover Source',
    elapsed_seconds:0,
    stage:'discovering',
    channel_name:targetCh.name,
    status_message:`Point 01: Starting pipeline for ${targetCh.name}...`,
    stage_timings:{},
  });
  startLiveTrackerPolling();
  try{
    const res=await api(`/channels/${targetCh.id}/play`,{method:'POST',body:JSON.stringify({link_count:1})});
    if(Array.isArray(res.rows)) renderProcessingRowsTable(res.rows);
    await syncLivePipelineStatus();
    if(res.async){
      toast(`Started clipping ${targetCh.name} in background — watching live progress...`);
    }else{
      await loadAll();
      toast(`Completed! ${res.total_videos_created || 0} videos stored in Drive.`);
    }
  }catch(err){
    stopLiveTrackerPolling();
    await syncLivePipelineStatus();
    toast(err.message);
  }
}

function renderOverview(){
  $('metric-channels').textContent=channels.length;
  if($('metric-idols')) $('metric-idols').textContent=allIdolWatchers.length;
  if($('metric-pools')) $('metric-pools').textContent=apiPools.length;
  $('metric-drive').textContent=driveStatus.connected?'Connected':'Off';
  renderOverviewIdolWatchers();
  api('/pipeline/rows').then(d => { if(d && Array.isArray(d.rows)) renderProcessingRowsTable(d.rows); }).catch(()=>{});
  const portfolioHtml = channels.length ? `
    <div style="overflow-x:auto;margin-bottom:14px;border:1px solid #252d43;border-radius:10px;background:#0e1422">
      <table style="width:100%;border-collapse:collapse;font-size:12px">
        <thead>
          <tr style="border-bottom:1px solid #252d43;color:#9aa4bf;text-align:left">
            <th style="padding:10px 12px">Channel</th>
            <th style="padding:10px 12px">Owner Gmail</th>
            <th style="padding:10px 12px">API Pool</th>
            <th style="padding:10px 12px">Drive Buffer</th>
            <th style="padding:10px 12px">Studio OAuth</th>
            <th style="padding:10px 12px;text-align:right">Action</th>
          </tr>
        </thead>
        <tbody>
          ${channels.map(c => {
            const totalClips = ((c.drive_days && c.drive_days.days) || []).reduce((acc, d) => acc + (d.count || 0), 0);
            return `<tr style="border-bottom:1px solid rgba(37,45,67,.55);cursor:pointer" data-open="${esc(c.id)}">
              <td style="padding:9px 12px;display:flex;align-items:center;gap:8px">${avatarHtml(c, 26)}<div><b>${esc(c.name)}</b><div class="muted-text" style="font-size:10px">${esc(c.handle || c.url)}</div></div></td>
              <td style="padding:9px 12px">${c.owner_email ? `<span style="color:#c3a3ff">📧 ${esc(c.owner_email)}</span>` : '<span class="muted-text">Unlinked</span>'}</td>
              <td style="padding:9px 12px">${c.api_pool && c.api_pool.pool_name ? esc(c.api_pool.pool_name) : '—'}</td>
              <td style="padding:9px 12px"><b>${totalClips}/21</b> clips (Next: D${(c.drive_days&&c.drive_days.storage_day_pointer)||1})</td>
              <td style="padding:9px 12px">${c.oauth_connected ? '<span style="color:#78dfb6">🟢 Active</span>' : '<span style="color:#ff9baa">Off</span>'}</td>
              <td style="padding:9px 12px;text-align:right"><button type="button" class="btn secondary" style="padding:5px 9px;font-size:10px" data-open="${esc(c.id)}">Open Studio →</button></td>
            </tr>`;
          }).join('')}
        </tbody>
      </table>
    </div>` : '';
  $('overview-channels').innerHTML=channels.length?(portfolioHtml + channels.slice(0,6).map(channelCard).join('')):'<div class="empty">No channels yet. Click "+ Add YouTube channel" and "🎮 ＋ Add Idol Streamer" to start.</div>';
  bindOpen();
  renderLiveTracker(liveState);
}

function renderChannels(){
  $('channels-grid').innerHTML=channels.length?channels.map(channelCard).join(''):'<div class="empty">No channels connected yet. Add your YouTube channel URL and your Idol streamer link.</div>';
  bindOpen();
}

function modal(html){$('modal-content').innerHTML=html;$('modal').classList.remove('hidden')}function closeModal(){$('modal').classList.add('hidden')}$('modal-close').onclick=closeModal;$('modal').onclick=e=>{if(e.target===$('modal'))closeModal()};

let _oauthPollTimer = null;
let _lastOauthPromptedId = null;
let _onDiscoverChannelsReady = null;
function promptOauthConfirmModal(p) {
  if (!p || !p.account_id || _lastOauthPromptedId === p.account_id) return;
  _lastOauthPromptedId = p.account_id;
  if (_oauthPollTimer) { clearInterval(_oauthPollTimer); _oauthPollTimer = null; }
  if (p.purpose === 'discover_channels' && typeof _onDiscoverChannelsReady === 'function') {
    _onDiscoverChannelsReady(p);
    return;
  }
  modal(`<h2>✅ Confirm Google Account Connection</h2>
    <div class="callout" style="margin:12px 0">
      <b>Google verified this account:</b>
      <div style="margin-top:6px">📧 Gmail: <b>${esc(p.email)}</b></div>
      ${p.yt_channel_title ? `<div>📺 YouTube Channel: <b>${esc(p.yt_channel_title)}</b></div>` : ''}
      <div>🎯 Purpose: <b>${p.purpose === 'drive' ? 'Google Drive Cloud Storage (' + esc(p.root_folder_name) + ')' : 'YouTube Studio Analytics & Video Manager'}</b></div>
    </div>
    <p class="sub">Are you sure you want to connect and save/manage data with this Gmail account?</p>
    <div class="modal-actions">
      <button type="button" class="btn secondary" id="oauth-reject">Cancel</button>
      <button type="button" class="btn primary" id="oauth-confirm">Yes, Confirm &amp; Connect</button>
    </div>`);
  $('oauth-reject').onclick = closeModal;
  $('oauth-confirm').onclick = async () => {
    try {
      await api('/oauth/google/confirm', {
        method: 'POST',
        body: JSON.stringify({
          account_id: p.account_id,
          purpose: p.purpose,
          target_channel_id: p.target_channel_id,
          root_folder_name: p.root_folder_name,
        }),
      });
      closeModal();
      await loadAll();
      renderIntegrations();
      if (active) openChannel(active.id);
      toast(`Confirmed & connected: ${p.email}`);
    } catch (err) {
      toast(err.message);
    }
  };
}
window.addEventListener('message', (ev) => {
  if (!ev.data || ev.data.type !== 'GOOGLE_OAUTH_VERIFIED') return;
  promptOauthConfirmModal(ev.data.payload);
});
function startOauthPopupWatcher(meta) {
  _lastOauthPromptedId = null;
  const startedAt = (Date.now() / 1000) - 2;
  if (_oauthPollTimer) clearInterval(_oauthPollTimer);
  let tries = 0;
  _oauthPollTimer = setInterval(async () => {
    tries += 1;
    if (tries > 180) { clearInterval(_oauthPollTimer); _oauthPollTimer = null; return; }
    try {
      const r = await api('/oauth/google/latest-unconfirmed?since=' + startedAt);
      if (r && r.pending) {
        promptOauthConfirmModal({ ...meta, ...r.pending });
      }
    } catch {}
  }, 1500);
}

function openAddApiPoolModal(){
  modal(`<h2>🔑 Add &amp; Verify API Pool (1 API = Max 3 Channels)</h2>
    <p class="sub">Every YouTube API Key must pass live Google server verification before saving.</p>
    <form id="api-pool-form">
      <label>Pool Name<input name="name" placeholder="API_Pool_${String(apiPools.length+1).padStart(2,'0')}"></label>
      <label>YouTube Data API v3 Key *
        <div style="display:flex;gap:8px">
          <input name="youtube_api_key" id="pool-api-key" required placeholder="AIzaSy...">
          <button type="button" class="btn secondary" id="btn-test-api-key">🔍 Verify Key</button>
        </div>
      </label>
      <div id="api-key-verify-badge" class="muted-text" style="margin:6px 0">Status: Unverified — Click "Verify Key" first.</div>
      <label>Max Channels per API (Hard lock: max 3)
        <select name="max_channels">
          <option value="3" selected>3 Channels / API (Strict 3-Channel Lock)</option>
          <option value="2">2 Channels / API (Safe 10k Daily Quota)</option>
        </select>
      </label>
      <label>OAuth client_secret.json (Required for Google Drive &amp; YouTube Studio popup)
        <textarea name="client_secret_json" id="pool-secret-text" rows="3" placeholder='{"web":{"client_id":"..."}}'></textarea>
      </label>
      <label>Or pick client_secret.json file<input type="file" id="pool-secret-file" accept=".json"></label>
      <div class="modal-actions"><button type="button" class="btn secondary" id="cancel">Cancel</button><button class="btn primary" id="btn-save-pool" disabled>Save Verified API Pool</button></div>
    </form>`);
  $('cancel').onclick=closeModal;
  $('pool-secret-file').onchange=async e=>{const f=e.target.files?.[0];if(f)$('pool-secret-text').value=await f.text()};
  $('btn-test-api-key').onclick=async()=>{
    const key=$('pool-api-key').value.trim();
    $('api-key-verify-badge').textContent='Testing against Google YouTube API v3...';
    try{
      const r=await api('/api-pools/verify-key',{method:'POST',body:JSON.stringify({youtube_api_key:key})});
      $('api-key-verify-badge').innerHTML=r.verified
        ?`<span style="color:#78dfb6">🟢 ${esc(r.status_text)}</span>`
        :`<span style="color:#ff9baa">🔴 ${esc(r.status_text)}</span>`;
      $('btn-save-pool').disabled=!r.verified;
    }catch(err){
      $('api-key-verify-badge').innerHTML=`<span style="color:#ff9baa">🔴 ${esc(err.message)}</span>`;
      $('btn-save-pool').disabled=true;
    }
  };
  $('api-pool-form').onsubmit=async e=>{
    e.preventDefault();
    const f=new FormData(e.target);
    try{
      const res=await api('/api-pools',{method:'POST',body:JSON.stringify({
        name:f.get('name'),
        youtube_api_key:f.get('youtube_api_key'),
        max_channels:Number(f.get('max_channels')),
        client_secret_json:f.get('client_secret_json'),
      })});
      await api(`/api-pools/${res.pool.id}/verify`,{method:'POST'});
      closeModal();
      await loadAll();
      renderIntegrations();
      toast(`Verified & Saved ${res.pool.name}`);
    }catch(err){toast(err.message)}
  };
}

function openConnectDriveModal(){
  modal(`<h2>◩ Connect Real Google Drive (Official Google OAuth)</h2>
    <p class="sub">Opens Google's official sign-in window so you can verify your Gmail account and upload clips directly into your Google Drive.</p>
    <form id="drive-connect-form">
      <label>Root Google Drive Folder Name *<input name="root_folder_name" id="drive-root-input" required value="${esc(driveStatus.root_folder_name||'AutoClipping_Channels')}"></label>
      <div class="modal-actions"><button type="button" class="btn secondary" id="cancel">Cancel</button><button type="submit" class="btn primary">🌐 Open Google Sign-In &amp; Verify</button></div>
    </form>`);
  $('cancel').onclick=closeModal;
  $('drive-connect-form').onsubmit=async e=>{
    e.preventDefault();
    const rootName=$('drive-root-input').value.trim();
    try{
      const res=await api('/oauth/google/start',{method:'POST',body:JSON.stringify({purpose:'drive',root_folder_name:rootName})});
      closeModal();
      window.open(res.auth_url,'google_oauth_popup','width=540,height=680');
      startOauthPopupWatcher({purpose:'channel',target_channel_id:id});
      startOauthPopupWatcher({purpose:'drive',root_folder_name:rootName});
    }catch(err){toast(err.message)}
  };
}

function openChannelPlayModal(ch){
  if(!driveStatus.connected){
    toast('Connect & verify Google Drive first!');
    openConnectDriveModal();
    return;
  }
  modal(`<h2>▶ Auto-Run: ${esc(ch.name)}</h2>
    <p class="sub">1 Link = 3 real vertical clips (first, second, third) + USA SEO JSON uploaded directly to Google Drive Day 1–7.</p>
    <form id="ch-play-form">
      <label>How many links do you want to discover &amp; clip? *
        <input type="number" name="link_count" min="1" max="21" value="1" required>
      </label>
      <div class="callout"><b>Verify-First Real Pipeline</b><span>Downloads real YouTube source video, detects facecam, renders 3 layouts with Meme + SFX, and uploads to Google Drive.</span></div>
      <div class="modal-actions"><button type="button" class="btn secondary" id="cancel">Cancel</button><button class="btn primary">▶ Start Auto-Pipeline</button></div>
    </form>`);
  $('cancel').onclick=closeModal;
  $('ch-play-form').onsubmit=async e=>{
    e.preventDefault();
    const count=Number(new FormData(e.target).get('link_count')||1);
    closeModal();
    toast(`Running ${count} link(s) (${count*3} videos) for ${ch.name}...`);
    try{
      liveServerOffsetSec=0;liveClientStartMs=Date.now();
      renderLiveTracker({active:true,progress_percent:5,current_point:1,point_label:'Point 01 · Watch Idol / Discover Source',elapsed_seconds:0,stage:'discovering',channel_name:ch.name,status_message:`Point 01: Starting ${count} link(s) for ${ch.name}...`,stage_timings:{}});
      startLiveTrackerPolling();
      const res=await api(`/channels/${ch.id}/play`,{method:'POST',body:JSON.stringify({link_count:count})});
      if(Array.isArray(res.rows)) renderProcessingRowsTable(res.rows);
      await syncLivePipelineStatus();
      if(res.async){
        toast(`Started clipping ${ch.name} (${count} link(s)) — watch live loading % in the Processing Table!`);
      }else{
        await loadAll();
        toast(`Success! ${res.total_videos_created || 0} real videos uploaded to Google Drive.`);
      }
    }catch(err){toast(err.message)}
  };
}

function openMasterPlayModal(){
  if(!driveStatus.connected){
    toast('Connect & verify Google Drive first!');
    openConnectDriveModal();
    return;
  }
  modal(`<h2>▶ Master Play — Studio Auto-Runner</h2>
    <p class="sub">Discover sources by keyword and generate 3 videos per link across verified channels.</p>
    <form id="master-play-form">
      <label>Links per channel (1 link = 3 videos) *
        <input type="number" name="link_count" min="1" max="7" value="1" required>
      </label>
      <label class="toggle-row" style="margin:12px 0">
        <span><b>Run All Channels (${channels.length})</b><small>Process every verified channel automatically</small></span>
        <input type="checkbox" id="mp-run-all" checked>
      </label>
      <div id="mp-channel-checks" style="display:grid;gap:6px;margin-top:8px">
        ${channels.map(c=>`<label style="display:flex;align-items:center;gap:8px;margin:2px 0"><input type="checkbox" name="cids" value="${esc(c.id)}" checked style="width:auto;margin:0"> ${esc(c.name)}</label>`).join('')}
      </div>
      <div class="modal-actions"><button type="button" class="btn secondary" id="cancel">Cancel</button><button class="btn primary">▶ Run Selected</button></div>
    </form>`);
  $('cancel').onclick=closeModal;
  $('mp-run-all').onchange=e=>{document.querySelectorAll('#mp-channel-checks input').forEach(cb=>cb.checked=e.target.checked)};
  $('master-play-form').onsubmit=async e=>{
    e.preventDefault();
    const count=Number(new FormData(e.target).get('link_count')||1);
    const runAll=$('mp-run-all').checked;
    const selected=[...document.querySelectorAll('#mp-channel-checks input:checked')].map(x=>x.value);
    closeModal();
    toast('Master Play running across channels...');
    try{
      const res=await api('/master-play',{method:'POST',body:JSON.stringify({link_count:count,run_all:runAll,channel_ids:selected})});
      if(Array.isArray(res.rows)) renderProcessingRowsTable(res.rows);
      startLiveTrackerPolling();
      await syncLivePipelineStatus();
      if(res.async){
        toast(`Master Play started for ${res.queued_channels || selected.length} channel(s) — watch live loading in Processing Table!`);
      }else{
        await loadAll();
        toast(`Master Play done: ${res.total_videos_created || 0} videos uploaded to Google Drive!`);
      }
    }catch(err){toast(err.message)}
  };
}

async function addChannel(){
  const poolOpts=apiPools.map(p=>`<option value="${esc(p.id)}" ${p.is_full?'disabled':''}>${esc(p.name)} (${p.used_slots}/${p.max_channels} slots${p.is_full?' - LOCKED':''})</option>`).join('');
  let existingAccts=[];
  try{
    const res=await api('/oauth/google/youtube-accounts');
    existingAccts=res.accounts||[];
  }catch{}

  let selectedAccount=existingAccts[0]||null;
  let selectedYtChannel=(selectedAccount && selectedAccount.discovered_channels && selectedAccount.discovered_channels[0])||null;

  modal(`<h2>➕ Add &amp; Verify YouTube Channel via Gmail</h2>
    <p class="sub">Sign in with the Gmail that owns your YouTube channel or Brand Account. We verify ownership and lock the official channel name, handle, and Studio OAuth automatically.</p>
    <div style="background:#0e1422;border:1px solid #252d43;border-radius:10px;padding:12px;margin:10px 0">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:8px">
        <b style="font-size:12px;color:#c3a3ff">Step 1 · Verify Gmail Owner Account</b>
        <button type="button" class="btn primary" id="btn-signin-gmail-ch" style="padding:7px 12px;font-size:11px">🔐 Sign in with Gmail / Brand Account</button>
      </div>
      <div id="gmail-acct-selector-wrap"></div>
      <div id="discovered-channels-wrap" style="margin-top:10px"></div>
    </div>
    <form id="channel-form">
      <div class="form-row">
        <label>Official YouTube Channel Name (Locked)<input name="name" id="ch-name-input" readonly required placeholder="Select a verified channel above"></label>
        <label>Verified Channel Handle / URL<input name="url" id="ch-url-input" readonly required placeholder="Auto-filled from Gmail"></label>
      </div>
      <label>Content keywords *<textarea name="keywords" rows="2" required placeholder="gta 6, roblox, minecraft"></textarea></label>
      <label>🎮 Idol Streamer Channel URL (Optional — Auto-clips Live Game &amp; Recent Uploads)<input name="idol_url" placeholder="https://www.youtube.com/@IShowSpeed"></label>
      <div class="form-row">
        <label>API Pool (Max 3 Channels/API)<select name="pool_id" id="ch-pool-select"><option value="">Auto-select open pool</option>${poolOpts}</select></label>
        <label>Audience Timezone<select name="timezone"><option value="America/New_York">America/New_York (USA Eastern)</option><option value="America/Chicago">America/Chicago (USA Central)</option><option value="America/Los_Angeles">America/Los_Angeles (USA Pacific)</option></select></label>
      </div>
      <div class="modal-actions">
        <button type="button" class="btn secondary" id="cancel">Cancel</button>
        <button type="submit" class="btn primary" id="btn-save-ch" disabled>Confirm &amp; Connect Verified Channel</button>
      </div>
    </form>`);

  function renderDiscoveredUi(){
    const acctWrap=$('gmail-acct-selector-wrap');
    const discWrap=$('discovered-channels-wrap');
    if(!acctWrap || !discWrap) return;

    if(!existingAccts.length){
      acctWrap.innerHTML=`<div class="muted-text">No Gmail YouTube account verified yet. Click <b>"Sign in with Gmail / Brand Account"</b> above to discover your channels.</div>`;
      discWrap.innerHTML='';
      $('btn-save-ch').disabled=true;
      return;
    }

    acctWrap.innerHTML=`
      <label style="margin:0;font-size:11px;color:#9aa4bf">Verified Gmail Accounts (${existingAccts.length})
        <select id="verified-gmail-select" style="margin-top:4px">
          ${existingAccts.map(a=>`<option value="${esc(a.id)}" ${selectedAccount && selectedAccount.id===a.id?'selected':''}>📧 ${esc(a.email)} (${(a.discovered_channels||[]).length} channel${(a.discovered_channels||[]).length===1?'':'s'})</option>`).join('')}
        </select>
      </label>`;

    $('verified-gmail-select').onchange=e=>{
      selectedAccount=existingAccts.find(x=>x.id===e.target.value)||null;
      selectedYtChannel=(selectedAccount && selectedAccount.discovered_channels && selectedAccount.discovered_channels[0])||null;
      renderDiscoveredUi();
    };

    const list=(selectedAccount && selectedAccount.discovered_channels)||[];
    if(!list.length){
      discWrap.innerHTML=`<div style="color:#ff9baa;font-size:12px">⚠️ No YouTube channel found under <b>${esc(selectedAccount.email)}</b>. Click <b>"Sign in with Gmail / Brand Account"</b> and pick the Brand Account that owns your YouTube channel.</div>`;
      selectedYtChannel=null;
      $('ch-name-input').value='';
      $('ch-url-input').value='';
      $('btn-save-ch').disabled=true;
      return;
    }

    if(!selectedYtChannel || !list.some(x=>x.yt_channel_id===selectedYtChannel.yt_channel_id)){
      selectedYtChannel=list[0];
    }

    discWrap.innerHTML=`<div style="font-size:11px;color:#9aa4bf;margin-bottom:6px">Step 2 · Select Channel Owned by <b>${esc(selectedAccount.email)}</b> (${list.length} found):</div>
      <div style="display:grid;gap:8px">${list.map(ch=>{
        const isSel=selectedYtChannel && selectedYtChannel.yt_channel_id===ch.yt_channel_id;
        return `<div data-pick-yt-ch="${esc(ch.yt_channel_id)}" style="display:flex;align-items:center;justify-content:space-between;gap:10px;padding:10px 12px;border-radius:9px;cursor:pointer;border:1px solid ${isSel?'#22D3EE':'#252d43'};background:${isSel?'rgba(34,211,238,.10)':'#10172A'}">
          <div style="display:flex;align-items:center;gap:10px;min-width:0">
            ${ch.avatar_url?`<img src="${esc(ch.avatar_url)}" style="width:40px;height:40px;border-radius:50%;object-fit:cover;flex-shrink:0">`:`<div class="channel-avatar" style="width:40px;height:40px;border-radius:50%">${esc((ch.title||'Y').slice(0,1).toUpperCase())}</div>`}
            <div style="min-width:0">
              <div style="font-weight:700;color:#fff;font-size:13px">${esc(ch.title)} ${isSel?'<span class="tag" style="background:#183b37;color:#78dfb6">✓ Selected</span>':''}</div>
              <div class="muted-text" style="font-size:11px">${esc(ch.custom_url||ch.yt_channel_id)} · ${ch.subscribers!=null?Number(ch.subscribers).toLocaleString()+' subs':'Hidden subs'} · ${Number(ch.views||0).toLocaleString()} views · ${Number(ch.videos||0).toLocaleString()} videos</div>
              ${ch.description?`<div class="muted-text" style="font-size:10px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:360px">${esc(ch.description)}</div>`:''}
            </div>
          </div>
          <span style="font-size:11px;font-weight:700;color:${isSel?'#22D3EE':'#9aa4bf'}">${isSel?'Verified':'Select'}</span>
        </div>`;
      }).join('')}</div>`;

    document.querySelectorAll('[data-pick-yt-ch]').forEach(el=>{
      el.onclick=()=>{
        selectedYtChannel=list.find(x=>x.yt_channel_id===el.dataset.pickYtCh)||null;
        renderDiscoveredUi();
      };
    });

    if(selectedYtChannel){
      $('ch-name-input').value=selectedYtChannel.title;
      $('ch-url-input').value=selectedYtChannel.custom_url ? `${selectedYtChannel.custom_url} (${selectedYtChannel.channel_url})` : selectedYtChannel.channel_url;
      $('btn-save-ch').disabled=false;
    }
  }

  renderDiscoveredUi();

  _onDiscoverChannelsReady = (p) => {
    const idx=existingAccts.findIndex(x=>x.id===p.account_id);
    const entry={
      id:p.account_id,
      email:p.email,
      display_name:p.display_name,
      yt_channel_id:p.yt_channel_id,
      yt_channel_title:p.yt_channel_title,
      discovered_channels:p.discovered_channels||[],
    };
    if(idx>=0) existingAccts[idx]=entry;
    else existingAccts.unshift(entry);
    selectedAccount=entry;
    selectedYtChannel=(entry.discovered_channels&&entry.discovered_channels[0])||null;
    renderDiscoveredUi();
    toast(`Verified Gmail ${p.email} (${(entry.discovered_channels||[]).length} channel(s) found)`);
  };

  $('cancel').onclick=()=>{ _onDiscoverChannelsReady=null; closeModal(); };
  $('btn-signin-gmail-ch').onclick=async()=>{
    try{
      const res=await api('/oauth/google/start',{method:'POST',body:JSON.stringify({purpose:'discover_channels'})});
      startOauthPopupWatcher({purpose:'discover_channels'});
      window.open(res.auth_url,'google_oauth_popup','width=540,height=680');
    }catch(err){toast(err.message)}
  };

  $('channel-form').onsubmit=async e=>{
    e.preventDefault();
    if(!selectedAccount || !selectedYtChannel) return;
    let f=new FormData(e.target);
    try{
      let res=await api('/channels',{
        method:'POST',
        body:JSON.stringify({
          oauth_account_id:selectedAccount.id,
          yt_channel_id:selectedYtChannel.yt_channel_id,
          keywords:f.get('keywords'),
          idol_url:f.get('idol_url'),
          pool_id:f.get('pool_id')||null,
          timezone:f.get('timezone'),
        }),
      });
      _onDiscoverChannelsReady=null;
      closeModal();
      await loadAll();
      nav('channels');
      toast(`Verified & connected "${res.name}" (${selectedAccount.email})`);
      if(!driveStatus.connected) openConnectDriveModal();
    }catch(err){toast(err.message)}
  };
}
$('add-channel').onclick=addChannel;

async function openChannel(id){
  active=channels.find(c=>c.id===id);if(!active)return;nav('channel');
  let [s,dd,iw]=await Promise.all([
    api('/channels/'+id+'/studio-analytics').catch(()=>api('/channels/'+id+'/stats')),
    api('/channels/'+id+'/drive-days'),
    api('/channels/'+id+'/idol-watchers')
  ]);
  const watchers=iw.watchers||[];
  const st=s.studio||{};
  const chMeta=s.channel||{};
  const displayTitle=chMeta.title||active.name;
  const displayHandle=chMeta.custom_url||active.handle||'';
  const displayAvatar=chMeta.avatar||active.avatar_url||'';
  const resolvedYtId=chMeta.yt_channel_id||active.yt_channel_id||'';
  if(resolvedYtId && !active.yt_channel_id) active.yt_channel_id=resolvedYtId;
  const ytStudioHref=getChannelYtStudioUrl(active);
  const isStudioOauth=Boolean(st.oauth_connected || active.studio_oauth_verified || (active.api_pool && active.api_pool.oauth_connected));
  let k=active.keywords||[];

  const allVideos=(s.series||[]);
  const sortedViews=allVideos.map(x=>Number(x.views||0)).sort((a,b)=>a-b);
  const medianViews=sortedViews.length?sortedViews[Math.floor(sortedViews.length/2)]:0;

  $('channel-detail').innerHTML=`<div class="channel-detail-head">
    ${displayAvatar?`<img src="${esc(displayAvatar)}" alt="" style="width:60px;height:60px;border-radius:50%;object-fit:cover;border:2px solid #22D3EE;flex-shrink:0">`:`<div class="channel-avatar" style="width:60px;height:60px;border-radius:50%;font-size:22px">${esc(displayTitle.slice(0,1).toUpperCase())}</div>`}
    <div style="flex:1;min-width:220px">
      <h1>${esc(displayTitle)} ${displayHandle?`<span class="muted-text" style="font-size:13px;font-weight:500">${esc(displayHandle)}</span>`:''} ${active.channel_verified?'<span class="tag" style="background:#183b37;color:#78dfb6">🟢 Verified</span>':'<span class="tag" style="background:#4a202d;color:#ff9baa">🔴 Unverified</span>'} ${active.owner_email?`<span class="tag" style="background:#262145;color:#c3a3ff">📧 Owner: ${esc(active.owner_email)}</span>`:''}</h1>
      <p><a href="${esc(active.url)}" target="_blank" style="color:#73dcef;text-decoration:none">${esc(active.url)} ↗</a> · ${esc(active.timezone||'America/New_York')} (+${active.stagger_offset_min||0}m) · ${k.map(esc).join(' / ')}</p>
    </div>
    <div class="detail-actions">
      <a class="yt-studio-box" href="${esc(ytStudioHref)}" target="_blank" rel="noopener" title="Open ${esc(displayTitle)} in YouTube Studio"><span class="yt-play-badge">▶</span><span>YT Studio</span><small>↗</small></a>
      <button class="btn secondary" id="detail-sync-yt">🔄 Sync YouTube</button>
      <button class="btn secondary" id="detail-connect-studio">🔐 Studio OAuth</button>
      <button class="btn primary" id="detail-play-channel">▶ Play Auto-Clip</button>
      <button class="btn secondary" id="detail-publish-next">▶ Publish Next Slot</button>
      <button class="btn secondary" id="edit-channel">Settings</button>
      <button class="btn secondary" id="delete-channel">Delete</button>
    </div>
  </div>

  <div class="panel" style="margin-bottom:14px">
    <div style="display:flex;justify-content:space-between;align-items:center;gap:12px;margin-bottom:10px;flex-wrap:wrap">
      <div><h3>📊 YouTube Studio Insights &amp; Monetization (28-Day + Lifetime)</h3><p class="muted-text">${esc(st.note||(isStudioOauth?'Studio OAuth active · 28-day YouTube Studio insights linked.':'Connect Studio OAuth to view 28-day Revenue, RPM, CPM, Shares, Likes & Comments.'))}</p></div>
      <span class="tag" style="background:${isStudioOauth?'#183b37':'#252a3d'};color:${isStudioOauth?'#78dfb6':'#9aa4bf'}">${isStudioOauth?'🟢 Studio OAuth Active':'OAuth Not Linked'}</span>
    </div>
    <div class="analytics-grid" style="margin-bottom:10px">
      <div class="analytics-card"><small>Estimated Revenue (28d)</small><b>${st.estimated_revenue!=null?'$'+Number(st.estimated_revenue).toFixed(2):(isStudioOauth?'$0.00 (YPP Pending)':'Connect OAuth')}</b></div>
      <div class="analytics-card"><small>Shorts RPM (28d)</small><b>${st.rpm!=null?'$'+Number(st.rpm).toFixed(3):(isStudioOauth?'— (YPP Pending)':'Connect OAuth')}</b></div>
      <div class="analytics-card"><small>Total Channel Views</small><b>${s.views==null?'—':Number(s.views).toLocaleString()}</b></div>
      <div class="analytics-card"><small>Subscribers</small><b>${s.subscribers==null?'—':Number(s.subscribers).toLocaleString()}</b></div>
    </div>
    <div class="analytics-grid">
      <div class="analytics-card"><small>Views (28d)</small><b>${st.views_28d!=null?Number(st.views_28d).toLocaleString():(isStudioOauth?'0':'—')}</b></div>
      <div class="analytics-card"><small>Likes (28d / Recent)</small><b>${st.likes_28d!=null?Number(st.likes_28d).toLocaleString():'—'}</b></div>
      <div class="analytics-card"><small>Shares / Comments (28d)</small><b>${(st.shares_28d!=null?Number(st.shares_28d).toLocaleString():'0')} / ${(st.comments_28d!=null?Number(st.comments_28d).toLocaleString():'0')}</b></div>
      <div class="analytics-card"><small>Watch Time (28d)</small><b>${st.watch_time_hours_28d!=null?Number(st.watch_time_hours_28d).toLocaleString()+' hrs':(isStudioOauth?'0 hrs':'Connect OAuth')}</b></div>
    </div>
  </div>

  <div class="panel" style="margin-bottom:14px">
    <div style="display:flex;justify-content:space-between;align-items:center;gap:12px;margin-bottom:10px;flex-wrap:wrap">
      <div><h3>🎮 Idol Streamer Auto-Watcher (Live Game + Recent Uploads)</h3><p class="muted-text">Auto-detects new Live Gaming streams &amp; recent gaming uploads from your Idol and renders 3 Shorts into Drive.</p></div>
      <button class="btn primary" id="btn-add-idol-watcher">🎮 ＋ Add Idol Streamer</button>
    </div>
    <div style="display:grid;gap:8px">
      ${watchers.length?watchers.map(w=>`
        <div style="display:flex;justify-content:space-between;align-items:center;padding:10px 12px;border:1px solid #252d43;border-radius:8px;background:#0e1422;gap:10px;flex-wrap:wrap">
          <div>
            <b>🎮 ${esc(w.idol_name||w.idol_url)}</b>
            <span class="tag" style="background:#1c344d;color:#73dcef">${w.watch_mode==='live_game_only'?'Live Game Only':'Live Game + Recent Uploads'} (${w.recency_days}d)</span>
            <div class="muted-text">${esc(w.last_status||'Watching...')}</div>
          </div>
          <div style="display:flex;gap:8px">
            <button class="btn secondary" data-poll-idol="${esc(w.id)}">⟳ Check &amp; Clip Now</button>
            <button class="btn secondary" data-del-idol="${esc(w.id)}" style="color:#ff9baa">Remove</button>
          </div>
        </div>
      `).join(''):'<div class="empty">No Idol streamer channels watched yet. Click "🎮 ＋ Add Idol Streamer" to watch your favorite gaming streamer automatically.</div>'}
    </div>
  </div>

  <div class="panel" style="margin-bottom:14px"><h3>Google Drive 7-Day Storage &amp; Publishing Loop (Next Save: Day ${dd.storage_day_pointer} · Next Publish: Day ${dd.publish_day_pointer})</h3>
    <div style="display:grid;grid-template-columns:repeat(7,minmax(0,1fr));gap:8px;margin-top:12px">${(dd.days||[]).map(d=>`<div style="background:#0e1422;border:1px solid ${d.is_next_storage?'#8b5cf6':'#252d43'};border-radius:8px;padding:10px"><b>Day ${d.day}</b><div class="muted-text">${d.count}/3 clips</div>${(d.slots||[]).map(sl=>`<div style="font-size:10px;color:#78dfb6;margin-top:4px">• ${esc(sl.slot_name)}.mp4</div>`).join('')||'<div style="font-size:9px;color:#5e6880;margin-top:4px">Empty</div>'}</div>`).join('')}</div>
  </div>

  <div class="panel" style="margin-bottom:14px">
    <div style="display:flex;justify-content:space-between;align-items:center;gap:12px;margin-bottom:10px;flex-wrap:wrap">
      <div><h3>🎬 YouTube Studio Content Manager (${allVideos.length} Videos)</h3><p class="muted-text">Search, filter by visibility, track viral outlier multipliers vs channel median, and edit or delete videos directly on YouTube.</p></div>
      <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap">
        <input id="yt-vid-search" placeholder="Search videos..." style="width:190px;margin:0;padding:7px 10px;font-size:12px">
        <select id="yt-vid-vis-filter" style="width:130px;margin:0;padding:7px 10px;font-size:12px">
          <option value="all">All Visibility</option>
          <option value="public">🟢 Public</option>
          <option value="unlisted">🟡 Unlisted</option>
          <option value="private">🔒 Private</option>
        </select>
      </div>
    </div>
    <div id="yt-studio-videos-list"></div>
  </div>`;

  function renderStudioVideos(){
    const box=$('yt-studio-videos-list');
    if(!box) return;
    if(!allVideos.length){
      box.innerHTML=`<div class="chart-placeholder">${esc(s.message||'Connect Studio OAuth or API Pool to load channel videos.')}</div>`;
      return;
    }
    const q=(($('yt-vid-search')&&$('yt-vid-search').value)||'').trim().toLowerCase();
    const vis=(($('yt-vid-vis-filter')&&$('yt-vid-vis-filter').value)||'all');
    const filtered=allVideos.filter(v=>{
      if(vis!=='all' && (v.privacy||'public')!==vis) return false;
      if(q && !(v.title||'').toLowerCase().includes(q) && !(v.description||'').toLowerCase().includes(q)) return false;
      return true;
    });
    if(!filtered.length){
      box.innerHTML='<div class="empty">No videos match the current search/visibility filter.</div>';
      return;
    }
    box.innerHTML=`<div style="display:grid;gap:8px">${filtered.map(v=>{
      const vw=Number(v.views||0), lk=Number(v.likes||0), cm=Number(v.comments||0);
      const eng=vw>0?(((lk+cm)/vw)*100).toFixed(1)+'%':'0.0%';
      const mult=(medianViews>0 && vw>=medianViews*1.5)?(vw/medianViews).toFixed(1):null;
      const priv=v.privacy||'public';
      const privBadge=priv==='public'
        ?'<span class="tag" style="background:#183b37;color:#78dfb6">🟢 Public</span>'
        :(priv==='unlisted'?'<span class="tag" style="background:#3d3418;color:#ffd36e">🟡 Unlisted</span>':'<span class="tag" style="background:#3a2230;color:#ff9baa">🔒 Private</span>');
      return `<div style="display:flex;justify-content:space-between;align-items:center;padding:10px 12px;border:1px solid #252d43;border-radius:10px;background:#0e1422;gap:12px;flex-wrap:wrap">
        <div style="display:flex;align-items:center;gap:12px;min-width:260px;flex:1">
          ${v.thumbnail?`<img src="${esc(v.thumbnail)}" alt="" style="width:96px;height:54px;border-radius:6px;object-fit:cover;flex-shrink:0;border:1px solid #252d43">`:''}
          <div style="min-width:0;flex:1">
            <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap">
              <b>${esc(v.title)}</b>
              ${privBadge}
              ${mult?`<span class="tag" style="background:#133845;color:#22D3EE">🔥 ${mult}× Outlier</span>`:''}
            </div>
            <div class="muted-text" style="margin-top:3px">👁 <b>${vw.toLocaleString()}</b> views · 👍 <b>${lk.toLocaleString()}</b> likes · 💬 <b>${cm.toLocaleString()}</b> comments · ⚡ <b>${eng}</b> engagement</div>
            ${v.description?`<div class="muted-text" style="font-size:10px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:460px;margin-top:2px">${esc(v.description)}</div>`:''}
          </div>
        </div>
        <div style="display:flex;gap:6px;flex-shrink:0">
          <a class="btn secondary" href="https://www.youtube.com/watch?v=${encodeURIComponent(v.id)}" target="_blank" style="text-decoration:none;padding:7px 10px;font-size:11px">↗ YouTube</a>
          <button class="btn secondary" data-edit-yt-vid="${esc(v.id)}">✏️ Edit</button>
          <button class="btn secondary" data-del-yt-vid="${esc(v.id)}" style="color:#ff9baa">🗑 Delete</button>
        </div>
      </div>`;
    }).join('')}</div>`;

    document.querySelectorAll('[data-edit-yt-vid]').forEach(b=>b.onclick=()=>{
      const vidObj=allVideos.find(x=>x.id===b.dataset.editYtVid);
      if(!vidObj) return;
      modal(`<h2>✏️ Edit YouTube Video</h2><form id="yt-vid-edit-form">
        <label>Title *<input name="title" required value="${esc(vidObj.title)}"></label>
        <label>Description<textarea name="description" rows="4">${esc(vidObj.description||'')}</textarea></label>
        <label>Visibility<select name="privacy"><option value="public" ${vidObj.privacy==='public'?'selected':''}>Public</option><option value="unlisted" ${vidObj.privacy==='unlisted'?'selected':''}>Unlisted</option><option value="private" ${vidObj.privacy==='private'?'selected':''}>Private</option></select></label>
        <div class="modal-actions"><button type="button" class="btn secondary" id="cancel">Cancel</button><button class="btn primary">Save to YouTube</button></div>
      </form>`);
      $('cancel').onclick=closeModal;
      $('yt-vid-edit-form').onsubmit=async e=>{
        e.preventDefault();
        const f=new FormData(e.target);
        try{
          await api(`/channels/${id}/videos/${vidObj.id}`,{method:'PUT',body:JSON.stringify({title:f.get('title'),description:f.get('description'),privacy:f.get('privacy')})});
          closeModal();
          toast('Video updated on YouTube!');
          openChannel(id);
        }catch(err){toast(err.message)}
      };
    });
    document.querySelectorAll('[data-del-yt-vid]').forEach(b=>b.onclick=async()=>{
      if(!confirm('Permanently delete this video from YouTube?')) return;
      try{
        await api(`/channels/${id}/videos/${b.dataset.delYtVid}`,{method:'DELETE'});
        toast('Video deleted from YouTube.');
        openChannel(id);
      }catch(err){toast(err.message)}
    });
  }

  renderStudioVideos();
  if($('yt-vid-search')) $('yt-vid-search').oninput=renderStudioVideos;
  if($('yt-vid-vis-filter')) $('yt-vid-vis-filter').onchange=renderStudioVideos;

  $('detail-sync-yt').onclick=async()=>{
    try{
      const r=await api(`/channels/${id}/sync-youtube`,{method:'POST'});
      toast(`Synced from YouTube: ${r.channel.title}`);
      await loadAll();
      openChannel(id);
    }catch(e){toast(e.message)}
  };
  $('detail-connect-studio').onclick=async()=>{
    try{
      const res=await api('/oauth/google/start',{method:'POST',body:JSON.stringify({purpose:'channel',channel_id:id})});
      startOauthPopupWatcher({purpose:'channel',target_channel_id:id});
      window.open(res.auth_url,'google_oauth_popup','width=540,height=680');
    }catch(e){toast(e.message)}
  };

  if($('btn-add-idol-watcher')) $('btn-add-idol-watcher').onclick=()=>openAddIdolWatcherModal(id);
  document.querySelectorAll('[data-poll-idol]').forEach(b=>b.onclick=async()=>{
    toast('Scanning Idol channel for Live Game & recent gaming uploads...');
    try{
      const r=await api(`/idol-watchers/${b.dataset.pollIdol}/poll-now`,{method:'POST',body:JSON.stringify({max_new_links:1})});
      toast(r.status);
      openChannel(id);
      loadAll();
    }catch(e){toast(e.message)}
  });
  document.querySelectorAll('[data-del-idol]').forEach(b=>b.onclick=async()=>{
    await api(`/idol-watchers/${b.dataset.delIdol}`,{method:'DELETE'});
    openChannel(id);
    loadAll();
    toast('Idol watcher removed');
  });
  $('detail-play-channel').onclick=()=>openChannelPlayModal(active);
  $('detail-publish-next').onclick=async()=>{try{const r=await api(`/channels/${id}/publish-next`,{method:'POST'});toast(r.action==='published_and_deleted'?`Published Day ${r.day_number} (${r.slot_name}) & deleted from Drive!`:r.message||r.error);openChannel(id);loadAll()}catch(e){toast(e.message)}};
  $('edit-channel').onclick=()=>editChannel(active);
  $('delete-channel').onclick=async()=>{if(confirm('Delete this channel workspace?')){await api('/channels/'+id,{method:'DELETE'});active=null;await loadAll();nav('channels');toast('Channel deleted')}};
}

function editChannel(c){modal(`<h2>Edit channel</h2><form id="edit-form"><label>Channel name<input name="name" value="${esc(c.name)}"></label><label>Keywords (comma separated)<textarea name="keywords" rows="3">${esc((c.keywords||[]).join(', '))}</textarea></label><div class="form-row"><label>Language<input name="language" value="${esc(c.language||'English')}"></label><label>Timezone<input name="timezone" value="${esc(c.timezone||'America/New_York')}"></label></div><label>Notes<input name="notes" value="${esc(c.notes||'')}"></label><div class="modal-actions"><button type="button" class="btn secondary" id="cancel">Cancel</button><button class="btn primary">Save changes</button></div></form>`);$('cancel').onclick=closeModal;$('edit-form').onsubmit=async e=>{e.preventDefault();let f=new FormData(e.target);try{await api('/channels/'+c.id,{method:'PUT',body:JSON.stringify({name:f.get('name'),keywords:f.get('keywords'),language:f.get('language'),timezone:f.get('timezone'),notes:f.get('notes')})});closeModal();await loadAll();active=channels.find(x=>x.id===c.id);openChannel(c.id);toast('Channel updated')}catch(err){toast(err.message)}}}
function fillDiscovery(){let s=$('discovery-channel');s.innerHTML=channels.map(c=>`<option value="${esc(c.id)}">${esc(c.name)}</option>`).join('')||'<option value="">Add a channel first</option>';topicOptions();}function topicOptions(){let c=channels.find(x=>x.id===$('discovery-channel').value);let mode=$('topic-mode').value;$('topic-label').classList.toggle('hidden',mode!=='choose');if(mode==='choose'&&c){$('topic-input').value=c.keywords?.[0]||'';$('topic-input').placeholder='Keywords: '+(c.keywords||[]).join(', ')}}
$('discovery-channel').onchange=topicOptions;$('topic-mode').onchange=topicOptions;
$('start-discovery').onclick=async()=>{let cid=$('discovery-channel').value;if(!cid){toast('Add a channel first');return}let topic=$('topic-mode').value==='choose'?$('topic-input').value.trim():'';$('discovery-status').textContent='Searching live streams first, then recent videos…';$('discovery-results').innerHTML='';try{let d=await api('/discover',{method:'POST',body:JSON.stringify({channel_id:cid,topic})});$('discovery-status').textContent=`Topic: ${d.topic} · ${d.kind==='live'?'Live sources found':'Video results'} · ${d.results.length} results`;$('discovery-results').innerHTML=d.results.length?`<div class="result-grid">${d.results.map(x=>`<article class="result-card"><img src="${esc(x.thumbnail)}" alt=""><div class="result-body">${x.kind==='live'?'<span class="live-badge">● LIVE</span>':''}<h4>${esc(x.title)}</h4><small>${esc(x.creator)}</small><button class="btn primary" data-select-source="${esc(x.video_id)}">Select source →</button></div></article>`).join('')}</div>`:`<div class="empty">${esc(d.message||'No eligible results found.')}</div>`;document.querySelectorAll('[data-select-source]').forEach(b=>b.onclick=async()=>{await api('/sources/'+b.dataset.selectSource+'/select',{method:'POST',body:JSON.stringify({channel_id:cid})});location.href='/?source_url='+encodeURIComponent('https://www.youtube.com/watch?v='+b.dataset.selectSource);});}catch(err){$('discovery-status').textContent=err.message;toast(err.message)}};
function styleCard(s){let cfg={};try{cfg=JSON.parse(s.config)}catch{}return `<article class="style-card"><div class="style-preview" style="background:linear-gradient(145deg,${esc(cfg.bg||'#30264f')},#101827)"><strong style="color:${esc(cfg.color||'#fff')}">${esc(cfg.sample||'YOUR CAPTIONS')}</strong><small>${esc(cfg.animation||'Word highlight')}</small></div><h3>${esc(s.name)}</h3><p>${esc(cfg.font||'Manrope')} · ${esc(cfg.sound||'No SFX')}</p><button class="btn secondary" data-delete-style="${esc(s.id)}">Delete profile</button></article>`}
function renderStyles(){$('styles-grid').innerHTML=styles.length?styles.map(styleCard).join(''):'<div class="empty">No style profiles yet.</div>';document.querySelectorAll('[data-delete-style]').forEach(b=>b.onclick=async()=>{await api('/styles/'+b.dataset.deleteStyle,{method:'DELETE'});await loadAll();renderStyles();toast('Style removed')})}
$('new-style').onclick=()=>{modal(`<h2>Create style profile</h2><form id="style-form"><label>Profile name<input name="name" required placeholder="Gaming Neon Style"></label><label>Apply to channel<select name="channel_id"><option value="">Global style</option>${channels.map(c=>`<option value="${esc(c.id)}">${esc(c.name)}</option>`).join('')}</select></label><div class="form-row"><label>Font family<select name="font"><option>Anton</option><option>Bangers</option><option>Bebas Neue</option><option>Montserrat Black</option></select></label><label>Caption animation<select name="animation"><option>word_pop</option><option>word_bounce</option><option>keyword_glow</option></select></label></div><div class="modal-actions"><button type="button" class="btn secondary" id="cancel">Cancel</button><button class="btn primary">Save style</button></div></form>`);$('cancel').onclick=closeModal;$('style-form').onsubmit=async e=>{e.preventDefault();let f=new FormData(e.target);await api('/styles',{method:'POST',body:JSON.stringify({name:f.get('name'),channel_id:f.get('channel_id')||null,config:{font:f.get('font'),animation:f.get('animation')}})});closeModal();await loadAll();renderStyles();toast('Style saved')}};

async function renderSchedule(){let sel=$('queue-channel-select');if(sel){let cur=sel.value;sel.innerHTML=channels.map(c=>`<option value="${esc(c.id)}">${esc(c.name)} (+${c.stagger_offset_min||0}m)</option>`).join('')||'<option value="">Add a channel first</option>';if(cur&&channels.some(c=>c.id===cur))sel.value=cur;sel.onchange=()=>renderSchedule();}let cid=sel?.value;if(!cid){$('schedule-list').innerHTML='<div class="empty">Add a YouTube channel first.</div>';return}let data=await api('/channels/'+cid+'/queue');let items=data.items||[];if(!items.length){$('schedule-list').innerHTML='<div class="empty">No clips queued yet. Run ▶ Play on a channel or click "+ Enqueue USA slot".</div>';return}$('schedule-list').innerHTML=items.map(it=>`<article class="schedule-day"><div style="display:flex;justify-content:space-between;align-items:center;gap:12px"><div><h3>${esc(it.slot_label||('DAY '+it.day))} · ${esc(it.title||it.clip_id)}</h3><small class="muted-text">USA Local: <b>${esc(it.scheduled_local||'—')}</b> · State: <b>${esc(it.review_state||'approved')}</b></small></div><button data-del-slot="${esc(it.id)}" style="background:none;border:0;color:#f99;font-size:18px;cursor:pointer">×</button></div></article>`).join('');document.querySelectorAll('[data-del-slot]').forEach(b=>b.onclick=async()=>{await api('/schedule/'+b.dataset.delSlot,{method:'DELETE'});renderSchedule()})}
$('add-schedule').onclick=()=>{let cid=$('queue-channel-select')?.value;if(!channels.length){toast('Add a channel first');return}modal(`<h2>Enqueue USA publishing slot</h2><form id="schedule-form"><label>Channel<select name="channel_id" required>${channels.map(c=>`<option value="${esc(c.id)}" ${c.id===cid?'selected':''}>${esc(c.name)}</option>`).join('')}</select></label><div class="form-row"><label>Slot Date<input name="slot_date" type="date" value="${new Date().toISOString().slice(0,10)}" required></label><label>Day Index (1-7)<input name="day_index" type="number" min="1" max="7" value="1" required></label></div><label>Daily Slot<select name="slot_index"><option value="0">First (08:30 AM USA)</option><option value="1">Second (01:00 PM USA)</option><option value="2">Third (07:30 PM USA)</option></select></label><label>Clip title<input name="title" required></label><div class="modal-actions"><button type="button" class="btn secondary" id="cancel">Cancel</button><button class="btn primary">Enqueue</button></div></form>`);$('cancel').onclick=closeModal;$('schedule-form').onsubmit=async e=>{e.preventDefault();let f=new FormData(e.target),chId=f.get('channel_id');await api(`/channels/${chId}/queue`,{method:'POST',body:JSON.stringify({day_index:Number(f.get('day_index')),slot_index:Number(f.get('slot_index')),slot_date:f.get('slot_date'),title:f.get('title')})});closeModal();renderSchedule();toast('Queued!')}};
if($('btn-publish-next')) $('btn-publish-next').onclick=async()=>{let cid=$('queue-channel-select')?.value;if(!cid)return;try{const r=await api(`/channels/${cid}/publish-next`,{method:'POST'});toast(r.action==='published_and_deleted'?`Published Day ${r.day_number} (${r.slot_name}) & deleted from Drive!`:r.message||r.error);renderSchedule();loadAll()}catch(e){toast(e.message)}};

function openYoutubeCookieModal(currentCookie){
  modal(`<h2>🍪 YouTube Cookie (Input or Upload)</h2>
    <p class="sub">Export <code>youtube_cookies.txt</code> from your <b>secondary (burner) Gmail</b> using "Get cookies.txt LOCALLY" so yt-dlp bypasses YouTube bot checks safely.</p>
    <div id="cookie-modal-badge" class="callout" style="margin:10px 0">
      <b>Current Status:</b> <span>${esc((currentCookie&&currentCookie.status_text)||'No cookie saved yet')}</span>
    </div>
    <form id="yt-cookie-form">
      <label>Option 1 — Upload <code>youtube_cookies.txt</code> file
        <input type="file" id="yt-cookie-file" accept=".txt">
      </label>
      <label>Option 2 — Paste Netscape Cookie Text directly *
        <textarea name="content" id="yt-cookie-text" rows="6" required placeholder="# Netscape HTTP Cookie File&#10;.youtube.com&#9;TRUE&#9;/&#9;TRUE&#9;1799999999&#9;LOGIN_INFO&#9;..."></textarea>
      </label>
      <label>Optional Test YouTube URL (for live yt-dlp verification)
        <input id="yt-cookie-test-url" placeholder="https://www.youtube.com/watch?v=dQw4w9WgXcQ">
      </label>
      <div class="modal-actions" style="flex-wrap:wrap">
        ${currentCookie&&currentCookie.installed?'<button type="button" class="btn secondary" id="btn-del-cookie" style="color:#ff9baa">🗑 Remove Cookie</button>':''}
        <button type="button" class="btn secondary" id="cancel">Cancel</button>
        <button type="button" class="btn secondary" id="btn-save-and-test-cookie">🧪 Save &amp; Test Cookie</button>
        <button type="submit" class="btn primary">💾 Save Cookie</button>
      </div>
    </form>`);
  $('cancel').onclick=closeModal;
  $('yt-cookie-file').onchange=async e=>{
    const f=e.target.files?.[0];
    if(f) $('yt-cookie-text').value=await f.text();
  };
  if($('btn-del-cookie')) $('btn-del-cookie').onclick=async()=>{
    await api('/youtube-cookie',{method:'DELETE'});
    closeModal();
    renderIntegrations();
    toast('YouTube cookie removed.');
  };
  $('btn-save-and-test-cookie').onclick=async()=>{
    const content=$('yt-cookie-text').value.trim();
    const testUrl=$('yt-cookie-test-url').value.trim();
    try{
      if(content){
        await api('/youtube-cookie',{method:'POST',body:JSON.stringify({content})});
      }
      $('cookie-modal-badge').innerHTML='<b>Testing live against YouTube via yt-dlp...</b>';
      const r=await api('/youtube-cookie/test',{method:'POST',body:JSON.stringify({test_url:testUrl})});
      $('cookie-modal-badge').innerHTML=r.verified
        ?`<span style="color:#78dfb6">🟢 ${esc(r.status_text)}</span>`
        :`<span style="color:#ff9baa">🔴 ${esc(r.status_text)}</span>`;
      renderIntegrations();
      toast(r.status_text);
    }catch(err){
      $('cookie-modal-badge').innerHTML=`<span style="color:#ff9baa">🔴 ${esc(err.message)}</span>`;
      toast(err.message);
    }
  };
  $('yt-cookie-form').onsubmit=async e=>{
    e.preventDefault();
    const content=$('yt-cookie-text').value.trim();
    try{
      const r=await api('/youtube-cookie',{method:'POST',body:JSON.stringify({content})});
      closeModal();
      renderIntegrations();
      toast(r.cookie.status_text);
    }catch(err){toast(err.message)}
  };
}

async function renderIntegrations(){
  const [pRes,dRes,cRes]=await Promise.all([api('/api-pools'),api('/drive/status'),api('/youtube-cookie').catch(()=>({installed:false,status_text:'Not configured'}))]);
  apiPools=pRes.pools||[];driveStatus=dRes;
  if($('pools-summary-tag')) $('pools-summary-tag').textContent=`${apiPools.length} Pool(s) · Max 3 Channels/Pool`;
  if($('api-pools-list')){
    $('api-pools-list').innerHTML=apiPools.length?apiPools.map(p=>`
      <div style="display:flex;justify-content:space-between;align-items:center;padding:12px;border:1px solid #252d43;border-radius:10px;background:#0e1422;gap:12px;flex-wrap:wrap">
        <div>
          <b>🔑 ${esc(p.name)}</b> <span class="tag" style="background:${p.verification&&p.verification.verified?'#183b37':'#4a202d'};color:${p.verification&&p.verification.verified?'#78dfb6':'#ff9baa'}">${p.verification&&p.verification.verified?'🟢 Verified':'🔴 Unverified'}</span> <span class="tag" style="background:${p.is_full?'#4a202d':'#183b37'};color:${p.is_full?'#ff9baa':'#78dfb6'}">${p.used_slots}/${p.max_channels} Channels</span>
          <div class="muted-text">Key: ${esc(p.youtube_api_key_masked)} · ${esc((p.verification&&p.verification.status_text)||'Click Verify Key')} · Assigned: ${(p.channels||[]).map(c=>esc(c.channel_name)).join(', ')||'None yet'}</div>
        </div>
        <div style="display:flex;gap:8px">
          <button class="btn secondary" data-verify-pool="${esc(p.id)}">🔍 Verify Key</button>
          <button class="btn secondary" data-del-pool="${esc(p.id)}" style="color:#ff9baa">Remove</button>
        </div>
      </div>
    `).join(''):'<div class="empty">No API Pools added yet. Click "🔑 ＋ Add API Pool" above to add your first YouTube API Key (supports unlimited pools, 3 channels max per pool).</div>';
    document.querySelectorAll('[data-verify-pool]').forEach(b=>b.onclick=async()=>{toast('Verifying API Key with Google...');try{const r=await api('/api-pools/'+b.dataset.verifyPool+'/verify',{method:'POST'});toast(r.status_text);renderIntegrations()}catch(e){toast(e.message)}});
    document.querySelectorAll('[data-del-pool]').forEach(b=>b.onclick=async()=>{await api('/api-pools/'+b.dataset.delPool,{method:'DELETE'});await loadAll();renderIntegrations();toast('API Pool removed')});
  }
  $('youtube-status').textContent=apiPools.length?`${apiPools.length} API Pool(s) active (3 channels max per pool)`:'No API Pool configured yet';
  $('gdrive-status').textContent=driveStatus.connected?`Connected (${driveStatus.account_email}) · Root: ${driveStatus.root_folder_name}`:'Not connected — Click Connect Google Drive';
  if($('yt-cookie-status')){
    $('yt-cookie-status').innerHTML=cRes.verified
      ?`<span style="color:#78dfb6">🟢 ${esc(cRes.status_text)}</span>`
      :(cRes.installed?`<span style="color:#fbbf24">🟡 ${esc(cRes.status_text)}</span>`:esc(cRes.status_text));
  }
  if($('btn-manage-cookie')) $('btn-manage-cookie').onclick=()=>openYoutubeCookieModal(cRes);
  if($('btn-test-cookie-card')) $('btn-test-cookie-card').onclick=async()=>{
    toast('Testing youtube_cookies.txt against YouTube...');
    try{
      const r=await api('/youtube-cookie/test',{method:'POST',body:JSON.stringify({})});
      toast(r.status_text);
      renderIntegrations();
    }catch(e){toast(e.message)}
  };
  updateDriveIndicators();
}

async function openAddIdolWatcherModal(defaultChannelId=null){
  if(!channels.length){
    toast('Create your destination YouTube channel first!');
    addChannel();
    return;
  }
  const chOpts=channels.map(c=>`<option value="${esc(c.id)}" ${c.id===defaultChannelId?'selected':''}>${esc(c.name)}</option>`).join('');
  modal(`<h2>🎮 Add Idol Streamer Auto-Watcher</h2>
    <p class="sub">Automatically detects when your Idol finishes a <b>Live Game</b> or posts a <b>Recent Gaming Upload</b> and renders 3 Shorts into Drive Day 1–7.</p>
    <form id="idol-watcher-form">
      <label>Your Destination Channel *<select name="channel_id" required>${chOpts}</select></label>
      <label>Idol Streamer YouTube Channel Link *<input name="idol_url" required placeholder="https://www.youtube.com/@IShowSpeed"></label>
      <label>Idol Display Name (Optional)<input name="idol_name" placeholder="Auto-detected from YouTube"></label>
      <div class="form-row">
        <label>Auto-Clip Filter Mode
          <select name="watch_mode">
            <option value="live_game_and_recent_uploads" selected>Live Game + Recent Gaming Uploads (Recommended)</option>
            <option value="live_game_only">Live Game Streams Only (Strict)</option>
          </select>
        </label>
        <label>Recent Window (Days)
          <select name="recency_days">
            <option value="1">Last 24 Hours (1 Day)</option>
            <option value="3">Last 3 Days</option>
            <option value="7" selected>Last 7 Days (Default)</option>
          </select>
        </label>
      </div>
      <label class="toggle-row" style="margin:10px 0">
        <span><b>Check &amp; Clip Latest Now After Saving</b><small>Immediately scan this Idol for a recent Live Game or gaming upload</small></span>
        <input type="checkbox" id="idol-scan-now-cb" checked>
      </label>
      <div class="callout"><b>Background Render Ready</b><span>Run <code>Start-AutoClip-Background.bat</code> once on Windows so this watcher keeps rendering even after you close Chrome or VS Code.</span></div>
      <div class="modal-actions"><button type="button" class="btn secondary" id="cancel">Cancel</button><button class="btn primary">🎮 ＋ Save &amp; Watch Idol</button></div>
    </form>`);
  $('cancel').onclick=closeModal;
  $('idol-watcher-form').onsubmit=async e=>{
    e.preventDefault();
    const f=new FormData(e.target);
    const targetCid=f.get('channel_id');
    const scanNow=$('idol-scan-now-cb').checked;
    try{
      const created=await api(`/channels/${targetCid}/idol-watchers`,{method:'POST',body:JSON.stringify({
        idol_url:f.get('idol_url'),
        idol_name:f.get('idol_name'),
        watch_mode:f.get('watch_mode'),
        recency_days:Number(f.get('recency_days')||7),
      })});
      closeModal();
      await loadAll();
      if(active&&active.id===targetCid) openChannel(targetCid);
      toast('Idol Streamer Watcher added & active!');
      if(scanNow&&created.watcher&&driveStatus.connected){
        try{
          const pollRes=await api(`/idol-watchers/${created.watcher.id}/poll-now`,{method:'POST',body:JSON.stringify({max_new_links:1})});
          await loadAll();
          if(active&&active.id===targetCid) openChannel(targetCid);
          toast(pollRes.status);
        }catch(pe){toast(pe.message)}
      }
    }catch(err){toast(err.message)}
  };
}

['btn-top-idol-streamer','btn-overview-idol-streamer','btn-panel-idol-streamer','btn-channels-idol-streamer'].forEach(id=>{if($(id)) $(id).onclick=()=>openAddIdolWatcherModal(active?active.id:null)});
if($('btn-overview-scan-now')) $('btn-overview-scan-now').onclick=async()=>{
  toast('Scanning all watched Idol Streamers...');
  try{
    const r=await api('/worker/tick',{method:'POST'});
    await loadAll();
    toast(r.summary||'Scan completed!');
  }catch(e){toast(e.message)}
};
['btn-top-api-pool','btn-overview-api-pool','btn-channels-api-pool','btn-integrations-api-pool','btn-pool-from-yt'].forEach(id=>{if($(id)) $(id).onclick=openAddApiPoolModal});
['btn-sidebar-drive','btn-banner-connect-drive','btn-connect-drive-card'].forEach(id=>{if($(id)) $(id).onclick=openConnectDriveModal});
if($('btn-master-play')) $('btn-master-play').onclick=openMasterPlayModal;
document.querySelectorAll('[data-integration]').forEach(b=>b.onclick=()=>{$('integration-help').classList.remove('hidden');$('integration-help').innerHTML='<h3>Gemini AI Setup</h3><p class="muted-text">Optional: Set GEMINI_API_KEY in .env for custom AI titles. Built-in USA Shorts SEO generator works out of the box.</p>'});

if($('btn-overview-track-run')) $('btn-overview-track-run').onclick=runOverviewTrackedPipeline;
if($('btn-toggle-step-timings')) $('btn-toggle-step-timings').onclick=()=>$('tracker-step-timings')?.classList.toggle('hidden');
async function init(){try{await loadAll();await syncLivePipelineStatus();renderOverview()}catch(e){toast(e.message)}}init();


async function handleClearProcessingCache(btn){
  const orig = btn ? btn.textContent : '';
  if(btn){ btn.disabled = true; btn.textContent = '🧹 Clearing...'; }
  try{
    const res = await api('/cache/clear', {method:'POST'});
    stopLiveTrackerPolling();
    liveServerOffsetSec = 0;
    liveClientStartMs = Date.now();
    renderLiveTracker({
      active: false,
      progress_percent: 0,
      current_point: 0,
      point_label: 'Point 00 / 05 · Ready',
      elapsed_seconds: 0,
      stage_timings: {},
      stage: 'idle',
      status_message: `Cleared ${res.removed_files || 0} temp file(s) (${res.freed_mb || 0} MB) & ${res.cleared_jobs || 0} stuck job(s). Completed videos preserved.`
    });
    if(typeof toast === 'function') toast(`Cache cleared (${res.removed_files || 0} temp files, ${res.freed_mb || 0} MB) — finished clips kept!`);
    if(typeof loadAll === 'function') await loadAll();
  }catch(e){
    if(typeof toast === 'function') toast('Clear cache failed: ' + (e.message || e), true);
  }finally{
    if(btn){ btn.disabled = false; btn.textContent = orig || '🧹 Clear Cache'; }
  }
}
['btn-top-clear-cache','btn-tracker-clear-cache'].forEach(id=>{
  const el = $(id);
  if(el) el.addEventListener('click', ()=>handleClearProcessingCache(el));
});


const selectedProcChannelIds = new Set();

function getSelectedProcChannels(){
  return Array.from(selectedProcChannelIds);
}

function renderProcessingRowsTable(rows){
  const tbody = $('processing-channels-tbody');
  if(!tbody) return;
  const list = Array.isArray(rows) ? rows : [];
  if(!list.length){
    tbody.innerHTML = '<tr><td colspan="6" class="muted-text" style="text-align:center;padding:12px">No channels yet — add a YouTube channel to see its live processing row here.</td></tr>';
    return;
  }
  tbody.innerHTML = list.map(r => {
    const cid = String(r.channel_id || '');
    const checked = selectedProcChannelIds.has(cid) ? 'checked' : '';
    const rowClasses = [selectedProcChannelIds.has(cid) ? 'is-selected' : '', r.active ? 'is-loading' : ''].filter(Boolean).join(' ');
    const pct = Math.max(0, Math.min(100, Number(r.progress_percent || 0)));
    const ptLabel = esc(r.point_label || 'Point 00 · Ready');
    const secStr = Number(r.elapsed_seconds || 0).toFixed(1) + 's';
    const stgBadge = r.paused
      ? '<span class="tag" style="background:rgba(245,158,11,.15);color:#fbbf24;border-color:#f59e0b55">⏸ Paused</span>'
      : (r.active
          ? `<span class="tag" style="display:inline-flex;align-items:center;gap:5px;background:rgba(34,211,238,.16);color:#55d8ed;border-color:#22d3ee66"><i class="proc-spinner"></i> Loading ${pct}% · ${secStr}</span>`
          : (r.stage === 'completed'
              ? '<span class="tag" style="background:rgba(86,214,160,.15);color:#56d6a0;border-color:#56d6a055">✓ Stored</span>'
              : (r.stage === 'failed'
                  ? '<span class="tag" style="background:rgba(239,68,68,.15);color:#f87171;border-color:#ef444455">⚠ Failed</span>'
                  : '<span class="tag muted">Stored · Ready</span>')));
    return `<tr class="${rowClasses}" data-proc-cid="${esc(cid)}">
      <td style="text-align:center"><input type="checkbox" class="proc-row-check" data-cid="${esc(cid)}" ${checked}></td>
      <td><b>${Number(r.no || 0)}</b></td>
      <td><div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap">${r.active ? '<i class="proc-spinner"></i>' : ''}<b>${esc(r.channel_name || cid)}</b>${stgBadge}</div><small class="muted-text" style="display:block;font-size:11px">${esc(r.status_message || 'Stored in processing list')}</small></td>
      <td><span class="tracker-point-badge" style="font-size:11px;padding:3px 8px">${ptLabel}</span></td>
      <td>
        <div class="proc-pct-cell">
          <div class="proc-mini-bar"><div class="proc-mini-fill" style="width:${pct}%"></div></div>
          <b style="min-width:42px;text-align:right;color:#55d8ed">${r.active ? '⟳ ' : ''}${pct}%</b>
        </div>
      </td>
      <td style="text-align:right">
        <div class="proc-row-btns">
          <button type="button" class="is-pause" data-row-act="pause" data-cid="${esc(cid)}" title="Pause this channel">⏸ Pause</button>
          <button type="button" class="is-resume" data-row-act="resume" data-cid="${esc(cid)}" title="Resume / Run this channel">▶ Resume</button>
          <button type="button" class="is-clear" data-row-act="clear" data-cid="${esc(cid)}" title="Clear temp cache for this channel only">🧹 Clear</button>
        </div>
      </td>
    </tr>`;
  }).join('');

  const selAll = $('proc-select-all');
  if(selAll){
    selAll.checked = list.length > 0 && list.every(r => selectedProcChannelIds.has(String(r.channel_id)));
  }

  tbody.querySelectorAll('.proc-row-check').forEach(cb => {
    cb.addEventListener('change', () => {
      const cid = cb.dataset.cid;
      if(cb.checked) selectedProcChannelIds.add(cid);
      else selectedProcChannelIds.delete(cid);
      const tr = cb.closest('tr');
      if(tr) tr.classList.toggle('is-selected', cb.checked);
      if(selAll) selAll.checked = list.length > 0 && list.every(r => selectedProcChannelIds.has(String(r.channel_id)));
    });
  });

  tbody.querySelectorAll('button[data-row-act]').forEach(btn => {
    btn.addEventListener('click', async () => {
      const act = btn.dataset.rowAct;
      const cid = btn.dataset.cid;
      if(!cid) return;
      if(act === 'pause') await pauseChannelsList([cid], btn);
      else if(act === 'resume') await resumeChannelsList([cid], btn);
      else if(act === 'clear') await clearSelectedChannelsList([cid], btn);
    });
  });
}

async function pauseChannelsList(cids, btn){
  if(!cids || !cids.length){ toast('Select at least one channel in the list first!', true); return; }
  const orig = btn ? btn.textContent : '';
  if(btn){ btn.disabled = true; btn.textContent = '⏸ Pausing...'; }
  try{
    const res = await api('/pipeline/pause-selected', {method:'POST', body:JSON.stringify({channel_ids: cids})});
    if(Array.isArray(res.rows)) renderProcessingRowsTable(res.rows);
    await syncLivePipelineStatus();
    toast(`Paused ${res.paused_count || 0} active job(s) for selected channel(s).`);
  }catch(e){
    toast('Pause failed: ' + (e.message || e), true);
  }finally{
    if(btn){ btn.disabled = false; btn.textContent = orig; }
  }
}

async function resumeChannelsList(cids, btn){
  if(!cids || !cids.length){ toast('Select at least one channel in the list first!', true); return; }
  const orig = btn ? btn.textContent : '';
  if(btn){ btn.disabled = true; btn.textContent = '▶ Resuming...'; }
  startLiveTrackerPolling();
  try{
    const res = await api('/pipeline/resume-selected', {method:'POST', body:JSON.stringify({channel_ids: cids, link_count: 1})});
    if(Array.isArray(res.rows)) renderProcessingRowsTable(res.rows);
    await syncLivePipelineStatus();
    if(typeof loadAll === 'function') await loadAll();
    if(res.errors && res.errors.length){
      toast('Resume error: ' + res.errors[0].error, true);
    }else{
      toast(`Resumed ${res.resumed_count || 0} channel(s) — loading in Processing Table!`);
    }
  }catch(e){
    toast('Resume failed: ' + (e.message || e), true);
  }finally{
    if(btn){ btn.disabled = false; btn.textContent = orig; }
  }
}

async function clearSelectedChannelsList(cids, btn){
  if(!cids || !cids.length){ toast('Select at least one channel in the list first!', true); return; }
  const orig = btn ? btn.textContent : '';
  if(btn){ btn.disabled = true; btn.textContent = '🧹 Clearing...'; }
  try{
    const res = await api('/cache/clear-selected', {method:'POST', body:JSON.stringify({channel_ids: cids})});
    if(Array.isArray(res.rows)) renderProcessingRowsTable(res.rows);
    await syncLivePipelineStatus();
    toast(`Cleared ${res.removed_files || 0} temp file(s) (${res.freed_mb || 0} MB) for selected channel(s) — finished clips kept!`);
  }catch(e){
    toast('Clear selected cache failed: ' + (e.message || e), true);
  }finally{
    if(btn){ btn.disabled = false; btn.textContent = orig; }
  }
}

const selAllBox = $('proc-select-all');
if(selAllBox){
  selAllBox.addEventListener('change', () => {
    document.querySelectorAll('#processing-channels-tbody .proc-row-check').forEach(cb => {
      cb.checked = selAllBox.checked;
      const cid = cb.dataset.cid;
      if(selAllBox.checked) selectedProcChannelIds.add(cid);
      else selectedProcChannelIds.delete(cid);
      const tr = cb.closest('tr');
      if(tr) tr.classList.toggle('is-selected', selAllBox.checked);
    });
  });
}
if($('btn-pause-selected')) $('btn-pause-selected').addEventListener('click', () => pauseChannelsList(getSelectedProcChannels(), $('btn-pause-selected')));
if($('btn-resume-selected')) $('btn-resume-selected').addEventListener('click', () => resumeChannelsList(getSelectedProcChannels(), $('btn-resume-selected')));
if($('btn-clear-selected-cache')) $('btn-clear-selected-cache').addEventListener('click', () => clearSelectedChannelsList(getSelectedProcChannels(), $('btn-clear-selected-cache')));


let latestUpdateInfo = null;
let updateDismissedVersion = '';

function renderAppVersionAndUpdateUI(verInfo, checkRes){
  const curV = (verInfo && verInfo.version) || (checkRes && checkRes.current_version) || '1.0.0';
  if($('sidebar-app-version')) $('sidebar-app-version').textContent = 'v' + curV;
  if($('settings-current-version')) $('settings-current-version').textContent = 'Installed: v' + curV;
  if(verInfo){
    if($('upd-github-repo') && !document.activeElement?.isSameNode($('upd-github-repo'))){
      $('upd-github-repo').value = verInfo.github_repo || '';
    }
    if($('upd-manifest-url') && !document.activeElement?.isSameNode($('upd-manifest-url'))){
      $('upd-manifest-url').value = verInfo.update_manifest_url || '';
    }
  }

  const topBtn = $('btn-top-check-update');
  const banner = $('app-update-banner');
  const settingsInstallBtn = $('btn-settings-apply-update');

  if(checkRes && checkRes.update_available){
    latestUpdateInfo = checkRes;
    const newV = checkRes.latest_version || '';
    if(topBtn){
      topBtn.textContent = `🚀 Update v${newV} Ready!`;
      topBtn.style.borderColor = '#22d3ee';
      topBtn.style.color = '#55d8ed';
    }
    if(settingsInstallBtn) settingsInstallBtn.classList.remove('hidden');
    if($('upd-status-text')){
      $('upd-status-text').textContent = `New version v${newV} available! ${checkRes.changelog ? 'Notes: ' + checkRes.changelog : ''}`;
    }
    if(banner && updateDismissedVersion !== newV){
      if($('app-update-banner-title')) $('app-update-banner-title').textContent = `🚀 Update Available: v${newV} (Installed: v${curV})`;
      if($('app-update-banner-msg')) $('app-update-banner-msg').textContent = checkRes.changelog || 'A newer build was published. Click "Update & Restart Now" to upgrade automatically while keeping all your channels, API keys & videos.';
      banner.classList.remove('hidden');
    }
  }else{
    if(topBtn){
      topBtn.textContent = `⬆ v${curV} · Updates`;
      topBtn.style.borderColor = '';
      topBtn.style.color = '';
    }
    if(settingsInstallBtn) settingsInstallBtn.classList.add('hidden');
    if(banner) banner.classList.add('hidden');
    if(checkRes && $('upd-status-text')){
      $('upd-status-text').textContent = checkRes.message || `Up to date on v${curV}.`;
    }
  }
}

async function checkAppUpdatesSilently(showToastOnResult = false){
  try{
    const verInfo = await api('/app/version');
    const chk = await api('/app/check-update');
    renderAppVersionAndUpdateUI(verInfo, chk);
    if(showToastOnResult){
      toast(chk.message || 'Update check complete.', !chk.ok && chk.configured);
    }
  }catch(e){
    if(showToastOnResult) toast('Update check error: ' + (e.message || e), true);
  }
}

async function applyRemoteAppUpdate(btn){
  const orig = btn ? btn.textContent : '';
  if(btn){ btn.disabled = true; btn.textContent = '⏳ Downloading & Installing Update...'; }
  try{
    const zipUrl = (latestUpdateInfo && latestUpdateInfo.zip_url) || '';
    const res = await api('/app/apply-update', {method:'POST', body: JSON.stringify({zip_url, auto_restart: true})});
    toast(`Updated to v${res.current_version}! Reloading AutoClipping Studio...`);
    setTimeout(() => window.location.reload(), 2200);
  }catch(e){
    toast('Update failed: ' + (e.message || e), true);
    if(btn){ btn.disabled = false; btn.textContent = orig; }
  }
}

if($('btn-top-check-update')) $('btn-top-check-update').addEventListener('click', () => checkAppUpdatesSilently(true));
if($('btn-check-update-now')) $('btn-check-update-now').addEventListener('click', () => checkAppUpdatesSilently(true));
if($('btn-banner-apply-update')) $('btn-banner-apply-update').addEventListener('click', () => applyRemoteAppUpdate($('btn-banner-apply-update')));
if($('btn-settings-apply-update')) $('btn-settings-apply-update').addEventListener('click', () => applyRemoteAppUpdate($('btn-settings-apply-update')));
if($('btn-banner-dismiss-update')) $('btn-banner-dismiss-update').addEventListener('click', () => {
  if(latestUpdateInfo) updateDismissedVersion = latestUpdateInfo.latest_version || '';
  if($('app-update-banner')) $('app-update-banner').classList.add('hidden');
});

if($('btn-save-update-cfg')){
  $('btn-save-update-cfg').addEventListener('click', async () => {
    try{
      const saved = await api('/app/update-config', {
        method: 'POST',
        body: JSON.stringify({
          github_repo: $('upd-github-repo') ? $('upd-github-repo').value : '',
          update_manifest_url: $('upd-manifest-url') ? $('upd-manifest-url').value : '',
        })
      });
      toast('Update source saved! Checking for updates...');
      await checkAppUpdatesSilently(true);
    }catch(e){
      toast('Failed to save update source: ' + (e.message || e), true);
    }
  });
}

if($('inp-upload-update-zip')){
  $('inp-upload-update-zip').addEventListener('change', async (ev) => {
    const file = ev.target.files && ev.target.files[0];
    if(!file) return;
    const fd = new FormData();
    fd.append('file', file);
    toast('Installing update from ZIP package...');
    try{
      const r = await fetch('/studio-api/app/upload-update-zip?auto_restart=true', {method:'POST', body: fd});
      const data = await r.json();
      if(!r.ok) throw new Error(data.detail || 'ZIP update failed');
      toast(`Updated to v${data.current_version} (${data.updated_files} files)! Reloading...`);
      setTimeout(() => window.location.reload(), 2200);
    }catch(e){
      toast(e.message || 'ZIP update failed', true);
    }finally{
      ev.target.value = '';
    }
  });
}

if($('btn-export-share-zip')){
  $('btn-export-share-zip').addEventListener('click', async () => {
    const btn = $('btn-export-share-zip');
    const orig = btn.textContent;
    btn.disabled = true;
    btn.textContent = '📦 Building Share ZIP...';
    try{
      const bumpV = $('share-bump-version') ? $('share-bump-version').value.trim() : '';
      const r = await fetch('/studio-api/app/export-share-zip', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({version: bumpV || null})
      });
      if(!r.ok) throw new Error('Export failed');
      const blob = await r.blob();
      const disp = r.headers.get('Content-Disposition') || '';
      const m = disp.match(/filename="([^"]+)"/);
      const fname = m ? m[1] : 'AutoClipping_Studio_Share.zip';
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = fname;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      toast(`Exported ${fname} — ready to share with another PC!`);
      await checkAppUpdatesSilently(false);
    }catch(e){
      toast(e.message || 'Share export failed', true);
    }finally{
      btn.disabled = false;
      btn.textContent = orig;
    }
  });
}

// Auto-check on initial load and every 10 minutes
setTimeout(() => checkAppUpdatesSilently(false), 1200);
setInterval(() => checkAppUpdatesSilently(false), 10 * 60 * 1000);


// === ZONGI Aurora Pro Queue, Event-Delegated Pause/Resume & Scoped Cache Controller ===
const proSelectedIds = new Set();
let proGlobalPaused = false;

async function proApi(path, opts = {}) {
  const res = await fetch('/studio-api/pro' + path, {
    headers: { 'Content-Type': 'application/json' },
    ...opts,
  });
  const data = await res.json().catch(() => ({ detail: 'Invalid server response' }));
  if (!res.ok) throw new Error(data.detail || 'Pro API request failed');
  return data;
}

function renderProTable(state) {
  if (!state) return;
  proGlobalPaused = !!state.global_paused;
  const gBtn = document.getElementById('btn-pro-global-pause');
  if (gBtn) {
    gBtn.textContent = proGlobalPaused ? '▶ Resume All' : '⏸ Pause All';
    gBtn.classList.toggle('is-paused', proGlobalPaused);
    gBtn.classList.toggle('is-running', !proGlobalPaused);
  }
  const wSel = document.getElementById('pro-max-workers');
  if (wSel && state.max_concurrent_workers) wSel.value = String(state.max_concurrent_workers);
  const peakChk = document.getElementById('pro-usa-peak-lock');
  if (peakChk) peakChk.checked = !!state.usa_peak_window_lock;

  const tbody = document.getElementById('pro-channels-tbody');
  if (!tbody) return;
  const rows = state.rows || [];
  if (!rows.length) {
    tbody.innerHTML = '<tr><td colspan="8" style="text-align:center;color:#94A3B8;padding:14px">No stored channels yet. Use <b>＋ Store Channel</b> above to add one to SQLite WAL.</td></tr>';
    return;
  }

  tbody.innerHTML = rows.map((r) => {
    const checked = proSelectedIds.has(r.id) ? 'checked' : '';
    const isWorking = r.active && !r.paused;
    const spinner = isWorking ? '<span class="zongi-spinner"></span>' : '';
    const pauseLabel = r.paused ? '▶ Resume' : '⏸ Pause';
    const pauseCls = r.paused ? 'is-paused' : 'is-running';
    return `
      <tr data-cid="${esc(r.id)}" class="${isWorking ? 'is-loading' : ''}">
        <td style="text-align:center"><input type="checkbox" class="pro-row-chk" data-cid="${esc(r.id)}" ${checked} /></td>
        <td><b>${Number(r.no || 0)}</b></td>
        <td>
          <div><b>${esc(r.name)}</b></div>
          <small style="color:#94A3B8">${esc(r.url)}</small>
        </td>
        <td>
          <div style="display:flex;align-items:center;gap:6px">
            ${spinner}
            <strong style="color:#22D3EE">${esc(r.stage)}</strong>
            <span style="color:#EC4899;font-size:11px;font-weight:700">${Number(r.elapsed_seconds || 0).toFixed(1)}s</span>
          </div>
          <small style="color:#CBD5E1">${esc(r.detail)}</small>
        </td>
        <td>
          <select class="zongi-select" data-pro-field="layout_mode" data-cid="${esc(r.id)}">
            <option value="splite50" ${r.layout_mode === 'splite50' ? 'selected' : ''}>splite50</option>
            <option value="Game big" ${r.layout_mode === 'Game big' ? 'selected' : ''}>Game big</option>
            <option value="Cam bottom" ${r.layout_mode === 'Cam bottom' ? 'selected' : ''}>Cam bottom</option>
          </select>
        </td>
        <td>
          <div class="proc-pct-cell">
            <div class="proc-mini-bar"><div class="proc-mini-fill" style="width:${Number(r.progress_percent || 0)}%"></div></div>
            <b style="color:#22D3EE">${Number(r.progress_percent || 0)}%</b>
          </div>
        </td>
        <td>
          <select class="zongi-select" data-pro-field="upload_mode" data-cid="${esc(r.id)}">
            <option value="auto_usa_peak" ${r.upload_mode === 'auto_usa_peak' ? 'selected' : ''}>Auto (USA Peak)</option>
            <option value="manual_review" ${r.upload_mode === 'manual_review' ? 'selected' : ''}>Manual Review</option>
          </select>
        </td>
        <td style="text-align:right">
          <div class="proc-row-btns">
            <button type="button" class="zongi-btn is-aurora" data-pro-act="run_now" data-cid="${esc(r.id)}">▶ Run Now</button>
            <button type="button" class="zongi-btn ${pauseCls}" data-pro-act="toggle_pause" data-paused="${r.paused ? '1' : '0'}" data-cid="${esc(r.id)}">${pauseLabel}</button>
            <button type="button" class="zongi-btn" data-pro-act="retry" data-cid="${esc(r.id)}">↻ Retry</button>
            <button type="button" class="zongi-btn is-danger" data-pro-act="clear_cache" data-cid="${esc(r.id)}">🧹 Clear</button>
          </div>
        </td>
      </tr>
    `;
  }).join('');
}

document.addEventListener('click', async (ev) => {
  try {
    const actBtn = ev.target.closest('[data-pro-act]');
    if (actBtn) {
      const cid = actBtn.dataset.cid;
      const act = actBtn.dataset.proAct;
      const pauseMode = document.getElementById('pro-pause-mode')?.value || 'immediate';
      const depth = document.getElementById('pro-cache-depth')?.value || 'safe';

      if (act === 'toggle_pause') {
        const nextPaused = actBtn.dataset.paused !== '1';
        actBtn.dataset.paused = nextPaused ? '1' : '0';
        actBtn.textContent = nextPaused ? '▶ Resume' : '⏸ Pause';
        actBtn.classList.toggle('is-paused', nextPaused);
        actBtn.classList.toggle('is-running', !nextPaused);
        const st = await proApi(`/channels/${cid}/pause`, {
          method: 'POST',
          body: JSON.stringify({ paused: nextPaused, mode: pauseMode }),
        });
        renderProTable(st);
        toast(nextPaused ? `Channel paused (${pauseMode})` : 'Channel resumed');
      } else if (act === 'clear_cache') {
        const res = await proApi('/cache/cleanup', {
          method: 'POST',
          body: JSON.stringify({ channel_ids: [cid], depth }),
        });
        renderProTable(res.state);
        toast(`Cleared channel cache (${depth}: ${res.removed_items} item(s))`);
      } else if (act === 'run_now' || act === 'retry') {
        const st = await proApi(`/channels/${cid}/run`, { method: 'POST', body: '{}' });
        renderProTable(st);
        toast(act === 'retry' ? 'Retrying channel pipeline...' : 'Channel worker started');
      }
      return;
    }

    if (ev.target.id === 'btn-pro-global-pause') {
      const nextPaused = !proGlobalPaused;
      const pauseMode = document.getElementById('pro-pause-mode')?.value || 'immediate';
      const gBtn = ev.target;
      gBtn.textContent = nextPaused ? '▶ Resume All' : '⏸ Pause All';
      gBtn.classList.toggle('is-paused', nextPaused);
      gBtn.classList.toggle('is-running', !nextPaused);
      const st = await proApi('/pause-global', {
        method: 'POST',
        body: JSON.stringify({ paused: nextPaused, mode: pauseMode }),
      });
      renderProTable(st);
      toast(nextPaused ? `Global pause active (${pauseMode})` : 'Global workers resumed');
    } else if (ev.target.id === 'btn-pro-store') {
      const st = await proApi('/channels', {
        method: 'POST',
        body: JSON.stringify({
          name: document.getElementById('pro-ch-name')?.value || '',
          url: document.getElementById('pro-ch-url')?.value || '',
          layout_mode: document.getElementById('pro-ch-layout')?.value || 'splite50',
          upload_mode: document.getElementById('pro-ch-upload')?.value || 'auto_usa_peak',
        }),
      });
      if (document.getElementById('pro-ch-name')) document.getElementById('pro-ch-name').value = '';
      if (document.getElementById('pro-ch-url')) document.getElementById('pro-ch-url').value = '';
      renderProTable(st);
      toast('Stored channel in SQLite WAL queue');
    } else if (ev.target.id === 'btn-pro-clear-selected') {
      if (!proSelectedIds.size) {
        toast('Select at least one channel checkbox first');
        return;
      }
      const depth = document.getElementById('pro-cache-depth')?.value || 'safe';
      const res = await proApi('/cache/cleanup', {
        method: 'POST',
        body: JSON.stringify({ channel_ids: Array.from(proSelectedIds), depth }),
      });
      renderProTable(res.state);
      toast(`Cleared selected cache (${depth}: ${res.removed_items} item(s))`);
    } else if (ev.target.id === 'btn-pro-clear-all') {
      const depth = document.getElementById('pro-cache-depth')?.value || 'safe';
      const res = await proApi('/cache/cleanup', {
        method: 'POST',
        body: JSON.stringify({ channel_ids: null, depth }),
      });
      renderProTable(res.state);
      toast(`Cleared all cache (${depth}: ${res.removed_items} item(s))`);
    } else if (ev.target.id === 'btn-pro-recover') {
      const res = await proApi('/recover', { method: 'POST', body: '{}' });
      renderProTable(res.state);
      toast(`Recovered ${res.recovered_count || 0} interrupted job(s)`);
    }
  } catch (err) {
    toast(err.message || 'Action failed');
  }
});

document.addEventListener('change', async (ev) => {
  try {
    if (ev.target.classList.contains('pro-row-chk')) {
      const cid = ev.target.dataset.cid;
      if (ev.target.checked) proSelectedIds.add(cid);
      else proSelectedIds.delete(cid);
    } else if (ev.target.id === 'pro-check-all') {
      document.querySelectorAll('.pro-row-chk').forEach((cb) => {
        cb.checked = ev.target.checked;
        if (cb.checked) proSelectedIds.add(cb.dataset.cid);
        else proSelectedIds.delete(cb.dataset.cid);
      });
    } else if (ev.target.dataset.proField) {
      const cid = ev.target.dataset.cid;
      const field = ev.target.dataset.proField;
      const st = await proApi(`/channels/${cid}`, {
        method: 'PATCH',
        body: JSON.stringify({ [field]: ev.target.value }),
      });
      renderProTable(st);
      toast('Channel setting saved to SQLite WAL');
    } else if (ev.target.id === 'pro-max-workers' || ev.target.id === 'pro-usa-peak-lock') {
      const st = await proApi('/settings', {
        method: 'POST',
        body: JSON.stringify({
          max_concurrent_workers: Number(document.getElementById('pro-max-workers')?.value || 2),
          usa_peak_window_lock: !!document.getElementById('pro-usa-peak-lock')?.checked,
        }),
      });
      renderProTable(st);
      toast('Pro worker & USA Peak settings updated');
    }
  } catch (err) {
    toast(err.message || 'Update failed');
  }
});

async function refreshProState() {
  try {
    const st = await proApi('/state');
    renderProTable(st);
  } catch {}
}
refreshProState();
setInterval(refreshProState, 1000);
