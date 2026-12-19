// Public, read-only Ananai -> OptList YML. No order, customer or admin tables.
const { createHash } = require('node:crypto');
const STORE = 'https://ananai.vercel.app/';
const BASE = 'https://iusvdyjeimqrgtomojux.supabase.co';
const MEDIA = BASE + '/storage/v1/object/public/ananai-shop/';
// This is the same public (anon/RLS) key as the storefront. Never use a service key.
const PUBLIC_KEY = 'sb_publishable_mBm_AmV5TFt4fCoPS8iQng_vR0TXcEe';
const SELECT = 'id,cat,name,art,desc,img,sizes,colors,in_stock,position';
const PAGE = 500;
// The free account fits 100 products including 43 existing manual listings.
// Follow the 57 models imported by XLSX by stable source ID, never by sort order.
// The complete eligible feed stays accessible at /api/optlist.xml?catalog=all.
const imported = new Set([
  'p8', 'p10', 'q0611', 'p21', 'p14', 'p13', 'p24', 'p25', 'p28', 'q1320',
  'q1321', 'q1400', 'q1401', 'q1410', 'q1411', 'p75', 'q1421', 'p76', 'p74', 'p33',
  'p34', 'p35', 'p38', 'p42', 'q1001', 'q1010', 'p44', 'p51', 'q0621', 'p15',
  'p17', 'p19', 'p22', 'p0', 'q0401', 'p3', 'p6', 'q0421', 'q0500', 'p77',
  'p78', 'q1711', 'q1720', 'q1721', 'q1800', 'q1810', 'q1811', 'q1820', 'q1821', 'p53',
  'p54', 'p58', 'p59', 'p60', 'p26', 'q0820', 'q0821'
]);

const xml = s => String(s ?? '').toWellFormed().replace(/[\x00-\x08\x0B\x0C\x0E-\x1F\uFFFE\uFFFF]/gu,'')
  .replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&apos;'}[c]));
const clean = s => String(s ?? '').replace(/\s+/g,' ').trim();
const tag = (k,v) => '<'+k+'>'+xml(v)+'</'+k+'>';
const param = (k,v) => v ? '<param name="'+xml(k)+'">'+xml(v)+'</param>' : '';
const digest = s => createHash('sha256').update(s).digest('hex');
const feedId = id => 'NA'+digest('ananai:'+id).slice(0,14).toUpperCase();
const catId = name => String(1+parseInt(digest('category:'+name).slice(0,7),16));
const norm = s=>clean(s).toLowerCase().replace(/ё/g,'е').replace(/[^a-zа-я0-9]/g,'');
const list = x=>Array.isArray(x)?x:[];
const pic = key => /^(?:owner|shop)\/[a-zA-Z0-9_-]+\.(?:png|webp|jpe?g)$/i.test(key) ? MEDIA + key : '';
const contact = /(?:https?:|www\.|t\.me\/|[<>@]|\+?\d(?:[\s()-]*\d){8,})/i;
const money = /(?:\d\s*(?:с|сом(?:ов|а)?|руб(?:лей|\.)?|KGS|RUB|₽|[$€])(?:$|[^\p{L}])|цена|скидк|распродажа|при заказе|бесплатно)/iu;
const packageLabel = /(?:^|[^\p{L}\p{N}])в\s+упаковке[\s:—–-]+(?:(?:по|микс)\s+)*([1-9]\d{0,4})(?!\d)(?:\s*шт(?:ук[аи]?)?(?!\p{L})|(?=[ \t]*(?:$|\n|[.,;!?](?!\d)|микс)))/iu;
function minimumQuantity(row){
  const label=packageLabel.exec(row.desc)||packageLabel.exec(row.name);
  return label ? Number(label[1]) : 1;
}

// Retain the independent OptList cards. These overlapping product families need a
// confirmed article match before they can be migrated without duplicate listings.
const existing = new Map([['p16','116'],['p18','116'],['p70','751'],['p71','726']]);
const uncertainColor = new Map([['q1801','молочный'],['q2200','мишками'],['q2801','розовый']]);
const packageMention = /в\s+упаковке/iu;
function hold(row,duplicates) {
  const {id,art,name,desc} = row;
  const sizes=list(row.sizes);
  if (!name || !row.cat || !pic(row.img) || typeof row.in_stock!=='boolean') return 'incomplete';
  if (existing.has(id) && clean(art).includes(existing.get(id))) return 'existing';
  if (duplicates.has(norm(name))) return 'duplicate';
  if (sizes.some(v=>typeof v==='number'&&!Number.isInteger(v)) || sizes.includes('Х/Л')) return 'size';
  if (/обхват головы/i.test(desc) && sizes.length===1 && sizes[0]===62) return 'head';
  if (id==='p5d9b47a1-d7a2-4a5a-86f9-8b2816a38180' && !art && !sizes.length) return 'swaddle';
  if (uncertainColor.has(id) && name.toLowerCase().includes(uncertainColor.get(id)) &&
     list(row.colors).some(c=>!clean(c.name).toLowerCase().includes(uncertainColor.get(id).slice(0,4)))) return 'color';
  if (packageMention.test(name+' '+desc) && !(packageLabel.test(desc)||packageLabel.test(name))) return 'pack';
  if ((/^(?:p46|p49|p50|p52|p56|p62|p63|p101)$/.test(id) && money.test(desc))) return 'terms';
  if (contact.test(name+' '+art)||money.test(name)) return 'review';
  return '';
}
function offer(row) {
  const name=clean(row.name).replace(/[.]+$/,'').replace(/Боди майка/gi,'Боди-майка')
    .replace('Ромпер-Лайкина двухстаронняя молния','Ромпер «Лайки» на двусторонней молнии')
    .replace('однатонный','однотонный').replace('карманашками','карманами')
    .replace('с Милки','Милки').replace('Складное набор','Складной набор')
    .replace('Пустышки температура измеритель','Пустышка-термометр')
    .replace('Эргорюкзак с сидушка','Эргорюкзак с сиденьем').replace('Эрго рюкзак','Эргорюкзак')
    .replace('Муслиновые полотенце','Муслиновое полотенце').replace('Гольфа с бантами','Гольфы с бантами');
  const colors=list(row.colors),images=[...new Set([pic(row.img),...colors.map(c=>pic(c.img))].filter(Boolean))];
  const labels = a => [...new Set(a.map(clean).filter(v=>v && !contact.test(v) && !money.test(v)))].join(', ');
  const sizes=labels(list(row.sizes)), shades=labels(colors.map(c=>c.name)), min=minimumQuantity(row);
  const details=clean(row.desc).replace(/(?:Модель|Товар) из оптового каталога Ananai\.?/gi,'')
    .replace(/интерлог/gi,'интерлок').replace(/(\d)\s*шт(?!\p{L})/giu,'$1 шт.').replace(/\.\./g,'.').replace(/\.(?=[А-ЯЁ])/g,'. ').trim();
  const body=details&&!money.test(details)&&!contact.test(details)&&!/в ассортименте|в наличии|на выбор|под заказ/i.test(details) ?
    details.slice(0,2200) : '';
  const description=[name+'.',body, min>1&&!packageMention.test(body)?'В упаковке '+min+' шт.':''].filter(Boolean).join(' ');
  const id=feedId(row.id);
  // Match the OptList template's zero convention and turn on "hide prices" in YML settings.
  // Never relabel a KGS amount as a ruble price.
  return '<offer id="'+id+'" available="'+row.in_stock+'">'+
    tag('url',STORE+'#model='+encodeURIComponent(row.id))+
    tag('price',0)+tag('currencyId','RUR')+tag('categoryId',catId(row.cat))+
    images.map(v=>tag('picture',v)).join('')+tag('name',name)+
    (row.art?tag('vendorCode',clean(row.art)):'')+tag('description',description)+
    (row.in_stock?'':tag('disabled','true')+tag('count',0))+
    (min>1?tag('min-quantity',min)+tag('sales_notes','Минимальная партия '+min+' шт.'):'')+
    (/Производство Китай/i.test(row.desc)?tag('country_of_origin','Китай'):'')+
    param('Размер',sizes)+param('Цвет',shades)+param('В упаковке',min>1?min+' шт.':'')+
    param('Наличие',row.in_stock?'В наличии':'Нет в наличии')+'</offer>';
}
function render(rows, selection=null) {
  const names=new Set(),duplicates=new Set(),ids=new Set(),cats=new Map(),offers=[],held=[];
  for (const r of rows) {
    const key=norm(r.name);
    if (names.has(key)) duplicates.add(key);
    names.add(key);
  }
  for (const r of rows) {
    const key=feedId(r.id);
    if (!r.id||ids.has(key)) throw new Error('Inconsistent snapshot');
    ids.add(key);
    if (selection && !selection.has(r.id)) continue;
    const reason=hold(r,duplicates);
    if (reason) {held.push([r.id,reason]);continue;}
    const k=catId(r.cat);
    if (cats.has(k)&&cats.get(k)!==r.cat) throw new Error('Category collision');
    cats.set(k,r.cat);
    offers.push(offer(r));
  }
  if (!offers.length) throw new Error('Empty catalog');
  const stamp=new Date(Date.now()+6*3600000).toISOString().slice(0,16)+'+06:00';
  const data=['<?xml version="1.0" encoding="UTF-8"?>','<yml_catalog date="'+stamp+'">','<shop>',
    tag('name','Ananai'),tag('company','Ananai'),tag('url',STORE),
    '<currencies><currency id="RUR" rate="1"/></currencies>','<categories>',
    ...[...cats].map(([id,name])=>'<category id="'+id+'">'+xml(name)+'</category>'),
    '</categories>','<offers>',...offers,'</offers>','</shop>','</yml_catalog>'].join('\n');
  if(Buffer.byteLength(data)>4400000) throw new Error('Exceeds response limit');
  return {data,held,count:offers.length};
}
async function fetchRows() {
  const rows=[];
  let total;
  do {
    const url=new URL('/rest/v1/ananai_items',BASE);
    url.search=new URLSearchParams({select:SELECT,order:'id.asc',offset:String(rows.length),limit:String(PAGE)});
    const res=await fetch(url,{headers:{apikey:PUBLIC_KEY,Prefer:'count=exact',Accept:'application/json'},
      signal:AbortSignal.timeout(8000),redirect:'error'});
    if(!res.ok) throw new Error('Catalog read failed');
    const range=/^(\d+)-(\d+)\/(\d+)$/.exec(res.headers.get('content-range')||'');
    if(!range || Number(range[1])!==rows.length || (total!==undefined && total!==Number(range[3]))) throw new Error('Incomplete response');
    total=Number(range[3]);
    const page=await res.json();
    if(!Array.isArray(page)||!page.length||rows.length+page.length!==Number(range[2])+1)throw new Error('Missing rows');
    rows.push(...page);
  }while(rows.length<total);
  return rows.sort((a,b)=>a.cat.localeCompare(b.cat,'ru')||a.position-b.position||a.id.localeCompare(b.id));
}
module.exports=async function handler(req,res){
  res.setHeader('X-Content-Type-Options','nosniff');
  res.setHeader('X-Robots-Tag','noindex, nofollow');
  if(!['GET','HEAD'].includes(req.method)){res.setHeader('Allow','GET, HEAD');res.statusCode=405;return res.end();}
  try {
    const full = new URL(req.url || '/', STORE).searchParams.get('catalog')==='all';
    const {data,count}=render(await fetchRows(),full ? null : imported);
    res.setHeader('Content-Type','application/xml; charset=utf-8');
    res.setHeader('Cache-Control','public, max-age=0, s-maxage=180, stale-if-error=3600');
    res.setHeader('X-Offer-Count',String(count));
    res.setHeader('Content-Length',Buffer.byteLength(data));
    res.statusCode=200;
    return res.end(req.method==='HEAD'?undefined:data);
  } catch {
    res.statusCode=503;res.setHeader('Cache-Control','no-store');res.setHeader('Retry-After','300');
    return res.end('Catalog temporarily unavailable');
  }
};
