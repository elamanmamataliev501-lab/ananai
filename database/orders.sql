-- Guest checkout uses a random, per-attempt UUID. Only the owner can read customer details.
create table public.ananai_orders (
  id bigint generated always as identity primary key,
  request_id uuid not null unique,
  payload_hash bytea not null,
  created_at timestamptz not null default now(),
  customer jsonb not null,
  items jsonb not null,
  units bigint not null,
  total numeric not null,
  unpriced_units bigint not null
);
alter table public.ananai_orders enable row level security;
revoke all on public.ananai_orders from public, anon, authenticated;
grant select (id, created_at, customer, items, units, total, unpriced_units) on public.ananai_orders to authenticated;
create policy order_owner_read on public.ananai_orders for select to authenticated using ((select private.is_admin()));

create function private.ananai_pack_qty(label text)
returns integer language sql immutable set search_path='' as $$
  select ((regexp_match(lower(label),
    '(?:^|[^[:alnum:]])в[[:space:]]+упаковке[[:space:]:—–-]+(?:(?:по|микс)[[:space:]]+)*([1-9][0-9]{0,4})(?![0-9])(?:[[:space:]]*шт(?:ук[аи]?)?(?![[:alpha:]])|(?=[ \t]*(?:$|\n|[.,;!?](?![0-9])|микс)))'))[1])::integer
$$;
revoke all on function private.ananai_pack_qty(text) from public, anon, authenticated;

create function private.ananai_submit_order(p_key uuid, p_customer jsonb, p_lines jsonb)
returns bigint language plpgsql security definer set search_path='' as $$
declare
  customer_data jsonb;
  snapshot jsonb := '[]';
  line jsonb;
  product public.ananai_items%rowtype;
  v_color text;
  v_size text;
  v_img text;
  qty integer;
  min_qty integer;
  units bigint := 0;
  unpriced bigint := 0;
  total numeric := 0;
  receipt bigint;
  prior_hash bytea;
  fingerprint bytea;
begin
  if p_key is null or jsonb_typeof(p_customer) is distinct from 'object' or jsonb_typeof(p_lines) is distinct from 'array' then
    raise exception 'Проверьте данные заказа.';
  end if;
  if jsonb_array_length(p_lines) not between 1 and 500 or octet_length(p_customer::text)>12000 or octet_length(p_lines::text)>250000 then
    raise exception 'Проверьте количество позиций и длину полей заказа.';
  end if;
  fingerprint := sha256(convert_to(jsonb_build_array(p_customer,p_lines)::text,'UTF8'));
  perform pg_advisory_xact_lock(hashtextextended(p_key::text,0));
  select o.id,o.payload_hash into receipt,prior_hash from public.ananai_orders o where o.request_id=p_key;
  if found then
    if prior_hash <> fingerprint then raise exception 'Этот заказ уже оформлен. Проверьте номер заказа.'; end if;
    return receipt;
  end if;
  customer_data := jsonb_build_object(
    'name',btrim(coalesce(p_customer->>'name','')), 'phone',btrim(coalesce(p_customer->>'phone','')),
    'city',btrim(coalesce(p_customer->>'city','')), 'method',coalesce(p_customer->>'method',''),
    'address',case when p_customer->>'method'='Курьером' then btrim(coalesce(p_customer->>'address','')) else '' end,
    'point',case when p_customer->>'method'='Пункт выдачи' then btrim(coalesce(p_customer->>'point','')) else '' end,
    'comment',btrim(coalesce(p_customer->>'comment','')));
  if length(customer_data->>'name') not between 1 and 160 or length(customer_data->>'city') not between 1 and 160
     or length(customer_data->>'phone') > 40 or length(regexp_replace(customer_data->>'phone','[^0-9]','','g')) not between 5 and 20
     or customer_data->>'method' not in ('Курьером','Пункт выдачи','Самовывоз')
     or (customer_data->>'method'='Курьером' and length(customer_data->>'address') not between 1 and 600)
     or (customer_data->>'method'='Пункт выдачи' and length(customer_data->>'point') not between 1 and 600)
     or length(customer_data->>'comment')>1500 then raise exception 'Проверьте имя, телефон и данные доставки.'; end if;
  for line in select value from jsonb_array_elements(p_lines) loop
    if jsonb_typeof(line) is distinct from 'object' or coalesce(line->>'quantity','') !~ '^[1-9][0-9]{0,4}$' then
      raise exception 'Проверьте количество товара.';
    end if;
    qty := (line->>'quantity')::integer;
    select i.* into product from public.ananai_items i where i.id=line->>'id' for share;
    if not found or product.version::text is distinct from line->>'version' then
      raise exception 'Каталог изменился. Проверьте заказ и подтвердите ещё раз.';
    end if;
    if not product.in_stock then raise exception 'Товар «%» — нет в наличии.',product.name; end if;
    min_qty := coalesce(private.ananai_pack_qty(product."desc"),private.ananai_pack_qty(product.name),1);
    if qty<min_qty then raise exception 'Минимальный заказ для «%» — % шт.',product.name,min_qty; end if;
    v_size := nullif(line->>'size','');
    if (v_size is null) <> (jsonb_array_length(product.sizes)=0)
       or (v_size is not null and not exists(select 1 from jsonb_array_elements_text(product.sizes) s where s=v_size))
       then raise exception 'Проверьте размер товара «%».',product.name; end if;
    v_color := btrim(coalesce(line->>'color',''));
    v_img := product.img;
    if jsonb_array_length(product.colors)>0 then
      select coalesce(nullif(c->>'img',''),product.img) into v_img from jsonb_array_elements(product.colors) c
        where c->>'name'=v_color limit 1;
      if not found then raise exception 'Проверьте цвет товара «%».',product.name; end if;
    elsif length(v_color) not between 1 and 60 then raise exception 'Укажите желаемый цвет товара.'; end if;
    snapshot := snapshot || jsonb_build_array(jsonb_build_object('id',product.id,'name',product.name,'art',product.art,
      'price',product.price,'quantity',qty,'size',v_size,'color',v_color,'image',v_img));
    units := units+qty;
    total := total+product.price*qty;
    if product.price=0 then unpriced := unpriced+qty; end if;
  end loop;
  insert into public.ananai_orders(request_id,payload_hash,customer,items,units,total,unpriced_units)
    values(p_key,fingerprint,customer_data,snapshot,units,total,unpriced) returning id into receipt;
  return receipt;
end $$;

-- Receipt lookup returns only the number, using the unguessable request key.
create function private.ananai_receipt(p_key uuid) returns bigint
language sql stable security definer set search_path='' as $$
  select id from public.ananai_orders where request_id=p_key
$$;
create function public.ananai_order_submit(p_key uuid,p_customer jsonb,p_lines jsonb) returns bigint
language sql security invoker set search_path='' as $$ select private.ananai_submit_order(p_key,p_customer,p_lines) $$;
create function public.ananai_order_receipt(p_key uuid) returns bigint
language sql stable security invoker set search_path='' as $$ select private.ananai_receipt(p_key) $$;
revoke all on function private.ananai_submit_order(uuid,jsonb,jsonb), private.ananai_receipt(uuid),
  public.ananai_order_submit(uuid,jsonb,jsonb), public.ananai_order_receipt(uuid) from public, anon, authenticated;
grant usage on schema private to anon, authenticated;
grant execute on function private.ananai_submit_order(uuid,jsonb,jsonb), private.ananai_receipt(uuid),
  public.ananai_order_submit(uuid,jsonb,jsonb), public.ananai_order_receipt(uuid) to anon, authenticated;
notify pgrst, 'reload schema';
