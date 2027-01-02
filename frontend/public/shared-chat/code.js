// Code in a reply: its language, a copy button and colours. Small on purpose; the editor page has the full thing.
// Everything is built from text nodes, so code can never become HTML.
const codeBox=(()=>{
const WORDS=new Set(('abstract and as assert async await begin bool boolean break case catch char class const continue create def default defer del delete do double elif else end enum except export extends false final finally float fn for foreach from func function global go if impl implements import in include insert instanceof int interface into is join lambda let long match module mut namespace new nil none nonlocal not null of on or order package pass private protected public raise readonly ref return select self set short static string struct super switch table then this throw throws trait true try type typeof undefined union unless update use using values var void when where while with yield').split(' '));
const QUERY=new Set('group by having limit offset left right inner outer full cross primary key foreign references index view distinct asc desc like between exists all alter drop add column begin commit'.split(' '));
const SAME={js:'javascript',mjs:'javascript',jsx:'javascript',ts:'typescript',tsx:'typescript',py:'python',sh:'bash',shell:'bash',zsh:'bash',console:'bash',ps1:'powershell',yml:'yaml',rb:'ruby',rs:'rust',cs:'c#',csharp:'c#',cpp:'c++',golang:'go',htm:'html',md:'markdown',kt:'kotlin'};
const SHOWN={javascript:'JavaScript',typescript:'TypeScript',python:'Python',bash:'Bash',powershell:'PowerShell',json:'JSON',html:'HTML',css:'CSS',sql:'SQL',yaml:'YAML',php:'PHP',java:'Java',go:'Go',rust:'Rust',ruby:'Ruby',markdown:'Markdown',xml:'XML',diff:'Thay đổi',text:'Văn bản',txt:'Văn bản',dockerfile:'Dockerfile',bat:'Batch'};
const HASH=/^(python|bash|powershell|yaml|ruby|toml|ini|dockerfile|makefile|r|perl|elixir|nginx|php)$/,DASH=/^(sql|lua|haskell)$/,PLAIN=/^(|text|txt|markdown|csv|log|plaintext|output)$/,TAGS=/^(html|xml|svg|vue|svelte)$/;
const STRING='"(?:\\\\.|[^"\\\\\\n])*"|\'(?:\\\\.|[^\'\\\\\\n])*\'';
const made=new Map();
function rule(lang){
  if(made.has(lang))return made.get(lang);
  // Each name is the colour class of its group
  const notes=TAGS.test(lang)?'<!--[\\s\\S]*?(?:-->|$)':['/\\*[\\s\\S]*?(?:\\*/|$)',...(HASH.test(lang)?['(?<![^\\s;(])#[^\\n]*']:DASH.test(lang)?['--[^\\n]*']:lang==='css'||lang==='json'?[]:['(?<!:)//[^\\n]*']),...(lang==='python'?['"""[\\s\\S]*?(?:"""|$)']:[])].join('|');
  const r=new RegExp('(?<c>'+notes+')|(?<s>'+(/^(javascript|typescript|go|bash)$/.test(lang)?'`(?:\\\\.|[^`\\\\])*`|':'')+STRING+')'+(TAGS.test(lang)?'|(?<k></?[\\w:-]+|/?>)|(?<f>[\\w:@-]+(?==))':'|(?<n>\\b(?:0x[\\da-f]+|\\d[\\d_]*(?:\\.\\d+)?(?:e[+-]?\\d+)?)\\b|#[\\da-f]{3,8}\\b)|(?<w>[\\p{L}_$@][\\p{L}\\p{N}_$-]*)(?<call>\\s*\\()?'),'giu');
  made.set(lang,r);return r;
}
function paint(text,lang){
  const out=[];
  if(lang==='diff'||lang==='patch')return text.split(/(?<=\n)/).map(l=>{const kind=/^(\+\+\+|---|@@|diff )/.test(l)?'c':l[0]==='+'?'add':l[0]==='-'?'cut':'';return kind?el('span',{className:'t-'+kind,textContent:l}):l});
  if(PLAIN.test(lang)||text.length>60000)return [text];
  const sql=lang==='sql';let at=0;
  for(const m of text.matchAll(rule(lang))){
    const g=m.groups;let word=m[0],kind=g.c!=null?'c':g.s!=null?'s':g.k!=null?'k':g.f!=null?'f':g.n!=null?'n':'';
    if(g.w!=null){word=g.w;const plain=word.includes('-')&&lang!=='css'?'':word;kind=sql&&QUERY.has(plain.toLowerCase())||WORDS.has(sql||lang==='powershell'?plain.toLowerCase():plain==='True'||plain==='False'||plain==='None'?plain.toLowerCase():plain)?'k':g.call!=null?'f':''}
    if(kind==='s'&&/^(json|yaml)$/.test(lang)&&/^\s*:/.test(text.slice(m.index+word.length,m.index+word.length+4)))kind='f';
    if(!kind)continue;
    if(m.index>at)out.push(text.slice(at,m.index));out.push(el('span',{className:'t-'+kind,textContent:word}));at=m.index+word.length;
  }
  out.push(text.slice(at));return out;
}
return (text,info)=>{
  const raw=info.trim().split(/[\s{:]/)[0].toLowerCase(),lang=SAME[raw]||raw,clean=text.replace(/\n$/,'');
  const button=iconButton('copy','Chép đoạn này',()=>copy(button.closest('.code').querySelector('pre').textContent,button));
  return el('div',{className:'code'},el('div',{className:'code-top'},el('span',{textContent:SHOWN[lang]||raw||'Mã'}),button),el('pre',{tabIndex:0},el('code',{},...paint(clean,lang))));
};
})();
