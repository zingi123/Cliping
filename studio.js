const $=id=>document.getElementById(id);let channels=[],styles=[],schedule=[],apiPools=[],allIdolWatchers=[],driveStatus={connected:false},active=null,config={};
async function api(path,opts={}){let r=await fetch('/studio-api'+path,{headers:{'Content-Type':'application/json'},...opts});let d=await r.json().catch(()=>({detail:'Unexpected server response'}));if(!r.ok)throw Error(d.detail||'Request failed');return d}
function toast(s){let t=$('toast');t.textContent=s;t.classList.add('show');setTimeout(()=>t.classList.remove('show'),3400)}function esc(s=''){return String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}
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

function channelCard(c){
  const poolTag=c.api_pool&&c.api_pool.pool_name?`<span class="tag" style="background:#1c344d;color:#73dcef">🔑 ${esc(c.api_pool.pool_name)}</span>`:`<span class="tag" style="background:#4a202d;color:#ff9baa">No API Pool</span>`;
  const idolCount=c.idol_watchers_count||0;
  const idolTag=`<span class="tag" style="background:${idolCount>0?'#1f3a36':'#252a3d'};color:${idolCount>0?'#78dfb6':'#9aa4bf'}">🎮 ${idolCount} Idol${idolCount===1?'':'s'}</span>`;
  return `<article class="channel-card" data-open="${esc(c.id)}">
    <div class="channel-top">
      <div class="channel-avatar">${esc((c.name||'Y').slice(0,1).toUpperCase())}</div>
      <div class="channel-title"><b>${esc(c.name)}</b><small>${esc(c.url)}</small></div>
      <div style="display:flex;gap:6px;flex-shrink:0">
        <button type="button" class="btn secondary" data-add-idol-card="${esc(c.id)}" title="Input Idol Streamer channel link" style="padding:7px 9px;font-size:10px">🎮 ＋ Idol</button>
        <button type="button" class="btn primary" data-play-channel="${esc(c.id)}" title="Auto-discover & generate 3 videos/link" style="padding:7px 11px;font-size:11px">▶ Play</button>
      </div>
    </div>
    <div style="margin-top:6px">${poolTag}${idolTag}<span class="tag muted">+${c.stagger_offset_min||0}m EST</span>${(c.keywords||[]).slice(0,2).map(k=>`<span class="tag">${esc(k)}</span>`).join('')}</div>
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
    box.innerHTML='<div class="empty">No Idol Streamer channel link added yet. Click <b>"🎮 ＋ Add Idol Streamer"</b> to paste your Idol's YouTube link and auto-clip their Live Games &amp; recent gaming uploads.</div>';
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

function renderOverview(){
  $('metric-channels').textContent=channels.length;
  if($('metric-idols')) $('metric-idols').textContent=allIdolWatchers.length;
  if($('metric-pools')) $('metric-pools').textContent=apiPools.length;
  $('metric-drive').textContent=driveStatus.connected?'Connected':'Off';
  renderOverviewIdolWatchers();
  $('overview-channels').innerHTML=channels.length?channels.slice(0,6).map(channelCard).join(''):'<div class="empty">No channels yet. Click "+ Add YouTube channel" and "🎮 ＋ Add Idol Streamer" to start.</div>';
  bindOpen();
}

function renderChannels(){
  $('channels-grid').innerHTML=channels.length?channels.map(channelCard).join(''):'<div class="empty">No channels connected yet. Add your YouTube channel URL and your Idol streamer link.</div>';
  bindOpen();
}

function modal(html){$('modal-content').innerHTML=html;$('modal').classList.remove('hidden')}function closeModal(){$('modal').classList.add('hidden')}$('modal-close').onclick=closeModal;$('modal').onclick=e=>{if(e.target===$('modal'))closeModal()};

function openAddApiPoolModal(){
  modal(`<h2>🔑 Add API Pool (1 API = Max 3 Channels)</h2>
    <p class="sub">Add unlimited YouTube API Keys. Each API Pool automatically locks at 3 channels maximum.</p>
    <form id="api-pool-form">
      <label>Pool Name<input name="name" placeholder="API_Pool_${String(apiPools.length+1).padStart(2,'0')}"></label>
      <label>YouTube Data API v3 Key *<input name="youtube_api_key" required placeholder="AIzaSy..."></label>
      <label>Max Channels per API (Hard lock: max 3)
        <select name="max_channels">
          <option value="3" selected>3 Channels / API (Strict 3-Channel Lock)</option>
          <option value="2">2 Channels / API (Safe 10k Daily Quota)</option>
        </select>
      </label>
      <label>OAuth client_secret.json (Optional — paste JSON or select file below)
        <textarea name="client_secret_json" id="pool-secret-text" rows="3" placeholder='{"installed":{"client_id":"..."}}'></textarea>
      </label>
      <label>Or pick client_secret.json file<input type="file" id="pool-secret-file" accept=".json"></label>
      <div class="modal-actions"><button type="button" class="btn secondary" id="cancel">Cancel</button><button class="btn primary">Save API Pool</button></div>
    </form>`);
  $('cancel').onclick=closeModal;
  $('pool-secret-file').onchange=async e=>{const f=e.target.files?.[0];if(f)$('pool-secret-text').value=await f.text()};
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
      closeModal();
      await loadAll();
      renderIntegrations();
      toast(`Saved ${res.pool.name} (${res.pool.used_slots}/${res.pool.max_channels} channels)`);
    }catch(err){toast(err.message)}
  };
}

function openConnectDriveModal(){
  modal(`<h2>◩ Connect Google Drive</h2>
    <p class="sub">Every channel creates &lt;Channel_Name&gt;/day 1..day 7 folders and stores first/second/third .mp4 + .json automatically.</p>
    <form id="drive-connect-form">
      <label>Google Drive Account Email *<input name="account_email" type="email" required value="${esc(driveStatus.account_email||'zinki1324@gmail.com')}"></label>
      <label>Root Drive Folder Name *<input name="root_folder_name" required value="${esc(driveStatus.root_folder_name||'AutoClipping_Channels')}"></label>
      <div class="modal-actions"><button type="button" class="btn secondary" id="cancel">Cancel</button><button class="btn primary">Connect &amp; Provision Day 1–7 Folders</button></div>
    </form>`);
  $('cancel').onclick=closeModal;
  $('drive-connect-form').onsubmit=async e=>{
    e.preventDefault();
    const f=new FormData(e.target);
    try{
      await api('/drive/connect',{method:'POST',body:JSON.stringify({
        account_email:f.get('account_email'),
        root_folder_name:f.get('root_folder_name'),
        connected:true,
      })});
      closeModal();
      await loadAll();
      renderIntegrations();
      toast('Google Drive connected & Day 1–7 folders ready!');
    }catch(err){toast(err.message)}
  };
}

function openChannelPlayModal(ch){
  if(!driveStatus.connected){
    toast('Connect Google Drive first!');
    openConnectDriveModal();
    return;
  }
  modal(`<h2>▶ Auto-Run: ${esc(ch.name)}</h2>
    <p class="sub">1 Link = 3 unique videos (first, second, third) + USA SEO JSON saved to Drive Day 1–7 automatically.</p>
    <form id="ch-play-form">
      <label>How many links do you want to discover &amp; clip? *
        <input type="number" name="link_count" min="1" max="21" value="1" required>
      </label>
      <div class="callout"><b>Hands-Free Mode</b><span>Searches famous creators' live streams from the last 7 days first, then regular videos, skipping duplicates.</span></div>
      <div class="modal-actions"><button type="button" class="btn secondary" id="cancel">Cancel</button><button class="btn primary">▶ Start Auto-Pipeline</button></div>
    </form>`);
  $('cancel').onclick=closeModal;
  $('ch-play-form').onsubmit=async e=>{
    e.preventDefault();
    const count=Number(new FormData(e.target).get('link_count')||1);
    closeModal();
    toast(`Running ${count} link(s) (${count*3} videos) for ${ch.name}...`);
    try{
      const res=await api(`/channels/${ch.id}/play`,{method:'POST',body:JSON.stringify({link_count:count})});
      await loadAll();
      toast(`Success! ${res.total_videos_created} videos stored in Drive.`);
    }catch(err){toast(err.message)}
  };
}

function openMasterPlayModal(){
  if(!driveStatus.connected){
    toast('Connect Google Drive first!');
    openConnectDriveModal();
    return;
  }
  modal(`<h2>▶ Master Play — Studio Auto-Runner</h2>
    <p class="sub">Discover sources by keyword and generate 3 videos per link across selected or all channels.</p>
    <form id="master-play-form">
      <label>Links per channel (1 link = 3 videos) *
        <input type="number" name="link_count" min="1" max="7" value="1" required>
      </label>
      <label class="toggle-row" style="margin:12px 0">
        <span><b>Run All Channels (${channels.length})</b><small>Process every channel automatically</small></span>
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
      await loadAll();
      toast(`Master Play done: ${res.total_videos_created} videos stored in Drive!`);
    }catch(err){toast(err.message)}
  };
}

function addChannel(){
  const poolOpts=apiPools.map(p=>`<option value="${esc(p.id)}" ${p.is_full?'disabled':''}>${esc(p.name)} (${p.used_slots}/${p.max_channels} slots${p.is_full?' - LOCKED':''})</option>`).join('');
  modal(`<h2>Add YouTube channel</h2><p class="sub">Auto-assigns to an open API Pool (max 3 channels/API) and creates Drive Day 1–7 folders.</p><form id="channel-form"><label>Your YouTube channel URL *<input name="url" required placeholder="https://www.youtube.com/@yourchannel"></label><label>Channel display name<input name="name" placeholder="Channel name"></label><label>Content keywords *<textarea name="keywords" rows="2" required placeholder="gta 6, roblox, minecraft"></textarea></label><label>🎮 Idol Streamer Channel URL (Optional — Auto-clips Live Game &amp; Recent Uploads)<input name="idol_url" placeholder="https://www.youtube.com/@IShowSpeed"></label><div class="form-row"><label>API Pool (Max 3 Channels/API)<select name="pool_id"><option value="">Auto-select open pool</option>${poolOpts}</select></label><label>Audience Timezone<select name="timezone"><option value="America/New_York">America/New_York (USA Eastern)</option><option value="America/Chicago">America/Chicago (USA Central)</option><option value="America/Los_Angeles">America/Los_Angeles (USA Pacific)</option></select></label></div><div class="modal-actions"><button type="button" class="btn secondary" id="cancel">Cancel</button><button class="btn primary">Save channel</button></div></form>`);
  $('cancel').onclick=closeModal;
  $('channel-form').onsubmit=async e=>{
    e.preventDefault();
    let f=new FormData(e.target);
    try{
      let res=await api('/channels',{method:'POST',body:JSON.stringify({url:f.get('url'),name:f.get('name'),keywords:f.get('keywords'),idol_url:f.get('idol_url'),pool_id:f.get('pool_id')||null,timezone:f.get('timezone')})});
      closeModal();
      await loadAll();
      nav('channels');
      toast(`Channel saved (USA offset +${res.stagger_offset_min}m)${res.idol_watcher?' + Idol Watcher active':''}`);
      if(!driveStatus.connected) openConnectDriveModal();
    }catch(err){toast(err.message)}
  };
}
$('add-channel').onclick=addChannel;

async function openChannel(id){
  active=channels.find(c=>c.id===id);if(!active)return;nav('channel');
  let [s,dd,iw]=await Promise.all([api('/channels/'+id+'/stats'),api('/channels/'+id+'/drive-days'),api('/channels/'+id+'/idol-watchers')]);
  const watchers=iw.watchers||[];
  let k=active.keywords||[];
  $('channel-detail').innerHTML=`<div class="channel-detail-head"><div class="channel-avatar">${esc(active.name.slice(0,1).toUpperCase())}</div><div><h1>${esc(active.name)}</h1><p>${esc(active.url)} · ${esc(active.timezone||'America/New_York')} (+${active.stagger_offset_min||0}m) · ${k.map(esc).join(' / ')}</p></div><div class="detail-actions"><button class="btn primary" id="detail-play-channel">▶ Play Auto-Clip</button><button class="btn secondary" id="detail-publish-next">▶ Publish Next Slot</button><button class="btn secondary" id="edit-channel">Edit</button><button class="btn secondary" id="delete-channel">Delete</button></div></div>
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
  <div class="analytics-grid"><div class="analytics-card"><small>Total channel views</small><b>${s.views==null?'—':Number(s.views).toLocaleString()}</b></div><div class="analytics-card"><small>Subscribers</small><b>${s.subscribers==null?'—':Number(s.subscribers).toLocaleString()}</b></div><div class="analytics-card"><small>Published videos</small><b>${s.videos==null?'—':Number(s.videos).toLocaleString()}</b></div><div class="analytics-card"><small>Links processed</small><b>${active.used_count||0}</b></div></div>
  <div class="chart-panel"><h3>Recent video views · Top videos</h3>${s.series&&s.series.length?`<div class="bars">${s.series.slice(0,8).map(v=>`<div class="bar-item" title="${esc(v.title)} · ${Number(v.views).toLocaleString()} views"><div class="bar" style="height:${Math.max(5,Math.round(v.views/Math.max(...s.series.map(z=>z.views),1)*130))}px"></div><small>${Number(v.views).toLocaleString()}</small></div>`).join('')}</div>`:`<div class="chart-placeholder">${esc(s.message||'Configure an API Pool to load channel analytics.')}</div>`}</div>`;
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

async function renderIntegrations(){
  const [pRes,dRes]=await Promise.all([api('/api-pools'),api('/drive/status')]);
  apiPools=pRes.pools||[];driveStatus=dRes;
  if($('pools-summary-tag')) $('pools-summary-tag').textContent=`${apiPools.length} Pool(s) · Max 3 Channels/Pool`;
  if($('api-pools-list')){
    $('api-pools-list').innerHTML=apiPools.length?apiPools.map(p=>`
      <div style="display:flex;justify-content:space-between;align-items:center;padding:12px;border:1px solid #252d43;border-radius:10px;background:#0e1422;gap:12px;flex-wrap:wrap">
        <div>
          <b>🔑 ${esc(p.name)}</b> <span class="tag" style="background:${p.is_full?'#4a202d':'#183b37'};color:${p.is_full?'#ff9baa':'#78dfb6'}">${p.used_slots}/${p.max_channels} Channels ${p.is_full?'(LOCKED FULL)':'(OPEN)'}</span>
          <div class="muted-text">Key: ${esc(p.youtube_api_key_masked)} · Assigned: ${(p.channels||[]).map(c=>esc(c.channel_name)).join(', ')||'None yet'}</div>
        </div>
        <button class="btn secondary" data-del-pool="${esc(p.id)}" style="color:#ff9baa">Remove</button>
      </div>
    `).join(''):'<div class="empty">No API Pools added yet. Click "🔑 ＋ Add API Pool" above to add your first YouTube API Key (supports unlimited pools, 3 channels max per pool).</div>';
    document.querySelectorAll('[data-del-pool]').forEach(b=>b.onclick=async()=>{await api('/api-pools/'+b.dataset.delPool,{method:'DELETE'});await loadAll();renderIntegrations();toast('API Pool removed')});
  }
  $('youtube-status').textContent=apiPools.length?`${apiPools.length} API Pool(s) active (3 channels max per pool)`:'No API Pool configured yet';
  $('gdrive-status').textContent=driveStatus.connected?`Connected (${driveStatus.account_email}) · Root: ${driveStatus.root_folder_name}`:'Not connected — Click Connect Google Drive';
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

async function init(){try{await loadAll();renderOverview()}catch(e){toast(e.message)}}init();
