"""Pruebas de regresión de Crocantoso Kitchen, sin red ni datos reales.
Ejecutar con Python 3, Playwright y Chromium instalados:
    python3 tests/regresion.py
Cada caso usa un perfil temporal. Una diferencia indica un fallo por revisar.
"""
import json
import shutil
import sys
from pathlib import Path
from playwright.sync_api import sync_playwright

html = Path(sys.argv[1] if len(sys.argv) > 1 else 'index.html').read_text(encoding='utf-8')
url = 'https://crocantoso.test/'
cases = []
def case(fn):
    cases.append(fn)
    return fn

common = """
const el = id => document.getElementById(id);
const val = (id,x) => { el(id).value=x; el(id).dispatchEvent(new Event('input',{bubbles:true})); };
const click = id => el(id).click();
function compras(){
    showTab('costs');
    for(const row of document.querySelectorAll('.purchase-item')){
        row.querySelector('.buy-check').click();
        row.querySelector('.buy-quantity').value=10;
        row.querySelector('.buy-price').value=1000;
    }
    click('savePurchase');
    for(const tipo of ['roll','label']){
        val('packKind',tipo);renderPackKind();val('packName',tipo);val('packPrice',1000);
        val('packWidth',28);val('packLength',20);val('packCutLength',20);
        val('labelWidth',30);val('labelHeight',20);val('packQuantity',100);
        click('savePack');
    }
    showTab('calc');
}
function configurar(repetido=false){
    showTab('costs');
    val('newFillingName','Queso fresco');click('createFilling');
    val('fillingPurchaseItem',fillingCatalog[0].id);val('fillingPurchaseWeight',100);
    val('fillingPurchasePrice',500);click('saveFillingPurchase');
    val('formatName','Mini');click('createProductFormat');
    val('variantName','Queso');
    for(let i=0;i<(repetido?2:1);i++){
        document.querySelectorAll('.variant-fill-id')[i].value=fillingCatalog[0].id;
        document.querySelectorAll('.variant-fill-qty')[i].value=3;
    }
    click('createProductVariant');
}
function producir(n,usarVariante=false,fecha=null){
    showTab('calc');click('startProduction');
    if(usarVariante)val('productionVariant',productVariants[0].id);
    val('productionUnits',n);
    if(fecha)val('productionDate',fecha);
    click('saveProduction');
    if(drafts.length||!production.length)throw Error(el('toastRoot').innerText);
}
function empacar(){
    val('packingRoll',packs[0].id);val('packingLabel',packs[1].id);
    val('packingCount20',1);click('confirmPacking');
    if(!packagingForLot(production.at(-1).id))throw Error(el('toastRoot').innerText);
}
function reserva(roll,label){
    openPendingUnitsDialog(pendingPools()[0].key);val('pendingRoll',roll.id);
    val('pendingLabel',label.id);val('pendingPack20',1);
    if(el('confirmPendingUnits').disabled)throw Error(el('pendingValidation').innerText);
    click('confirmPendingUnits');
}
function precio(producto){
    showTab('sales');val('priceProduct',producto);val('priceName','Frito');
    val('pricePackSize',20);val('priceAmount',5000);click('saveSalesPrice');
    if(!salesPrices.some(x=>x.productName===producto))throw Error(el('toastRoot').innerText);
}
function cobrar(cliente){
    showTab('sales');click('openCashRegister');
    document.querySelector('.sale-choice[data-size="20"]').click();
    document.querySelector('[data-mode="frito"]').click();
    val('cartCustomer',cliente);val('cashReceived',5000);click('checkout');
}
"""
def js(body):
    return page.evaluate('async () => {'+common+body+'}')

@case
def precio_tradicional():
    return js("""
    compras();producir(20);empacar();
    const producto=salesInventorySnapshot().products[0].productName;
    val('priceName','Normal');val('pricePackSize',20);val('priceAmount',5000);
    click('saveSalesPrice');
    return {producto,opciones:[...el('priceProduct').options].map(o=>o.value),
        precios:salesPrices.length,bolsas:salesInventorySnapshot().totalBags};
    """), 'un precio para el producto empacado', lambda x:x['precios']==1 and x['producto'] in x['opciones']

@case
def variantes_al_recargar():
    js("compras();configurar();showTab('calc');click('startProduction');")
    page.reload()
    return js("""
    showTab('production');
    const opciones=()=>[...el('productionVariant').options].map(o=>o.textContent);
    const antes=opciones();showTab('costs');showTab('production');
    return {guardadas:productVariants.length,antes,despues:opciones()};
    """), 'mismas opciones antes y después de visitar Compras', lambda x:x['guardadas']==1 and x['antes']==x['despues']

@case
def relleno_repetido():
    return js("""
    compras();configurar(true);
    if(productVariants.length){
       showTab('calc');click('startProduction');val('productionVariant',productVariants[0].id);
       val('productionUnits',20);click('saveProduction');
    }
    return {lotes:production.length,stock:fillingStock(fillingCatalog[0])};
    """), 'saldo de relleno no negativo', lambda x:x['stock']['left']>=0

@case
def informe_local():
    return js("""
    compras();producir(20,false,'2026-01-31T23:30');showTab('control');
    val('reportMonth','2026-01');renderReport();
    return {fechaUTC:production[0].date,enero:reportRuns().length};
    """), 'un lote en enero en Santiago', lambda x:x['enero']==1

@case
def materiales_reserva():
    return js("""
    compras();producir(40);empacar();
    const nuevos=packs.map(p=>({...p,id:uid(),name:p.name+' B'}));
    packs.push(...nuevos);reserva(...nuevos);
    return {bolsas:salesInventorySnapshot().totalBags,consumos:packs.map(packUsedCount)};
    """), 'un corte y una etiqueta de cada compra', lambda x:x['bolsas']==2 and x['consumos']==[1,1,1,1]

@case
def procedencia_reserva():
    return js("""
    compras();configurar();producir(10,true);producir(10,true);reserva(...packs);
    precio(production[0].productName);cobrar('Prueba');
    return {origen:sales[0].consumedPackages[0].packageSources,resumen:sales[0].sourceAllocationsSnapshot};
    """), 'dos lotes con diez unidades por lote en el resumen', lambda x:len(x['resumen'])==2 and all(r['units']==10 for r in x['resumen'])

@case
def respaldo_invalido():
    return js("""
    compras();producir(20);empacar();
    const antes=purchases.length;openSettings();
    const file=new File([JSON.stringify({recipes,production:[null]})],'prueba.json');
    await el('importFile').onchange({target:{files:[file]}});
    return {antes,despues:JSON.parse(localStorage.crocantoso_purchases).length,
        lotes:JSON.parse(localStorage.formulador_production),aviso:el('toastRoot').lastChild.textContent};
    """), 'rechazar sin modificar compras ni lotes', lambda x:x['despues']==x['antes'] and x['lotes'][0] is not None

@case
def sin_espacio():
    return js("""
    showTab('costs');val('packKind','roll');renderPackKind();
    val('packName','A');val('packPrice',1000);val('packWidth',28);val('packLength',20);val('packCutLength',20);
    const original=Storage.prototype.setItem;
    Storage.prototype.setItem=function(k,v){
        if(k==='crocantoso_packs')throw new DOMException('Sin espacio','QuotaExceededError');
        return original.call(this,k,v);
    };
    try{click('savePack')}finally{Storage.prototype.setItem=original}
    return {memoria:packs.length,guardados:JSON.parse(localStorage.crocantoso_packs||'[]').length,
        avisos:el('toastRoot').textContent};
    """), 'mismo inventario en pantalla y en disco, sin mensaje de éxito', lambda x:x['memoria']==x['guardados'] and 'Material registrado' not in x['avisos']

@case
def venta_y_anulacion():
    return js("""
    compras();configurar();producir(20,true);empacar();precio(production[0].productName);
    cobrar('A');const alVender=salesInventorySnapshot().totalBags;
    openSaleDetail(sales[0].id);click('voidSale');
    return {alVender,alAnular:salesInventorySnapshot().totalBags,ventas:sales.length};
    """), 'recuperar la bolsa al anular', lambda x:x==dict(alVender=0,alAnular=1,ventas=0)

@case
def venta_dos_pestanas():
    js("compras();configurar();producir(20,true);empacar();precio(production[0].productName);")
    otra=page.context.new_page()
    otra.on('dialog',lambda d:d.accept())
    otra.goto(url)
    js("cobrar('A');")
    otra.evaluate('() => {'+common+"cobrar('B');}")
    antes=js("return sales.map(x=>x.customerName)")
    otra.close()
    page.reload()
    return js("return sales.map(x=>[x.customerName,x.status])"), 'conservar la primera venta incluso si otra pestaña cobra', lambda x:antes==['A'] and any(t[0]=='A' for t in x)

@case
def venta_desde_detalle():
    return js("""
    compras();configurar();producir(20,true);empacar();precio(production[0].productName);
    showTab('costs');val('variantName','Doble');document.querySelector('.variant-fill-id').value=fillingCatalog[0].id;
    document.querySelector('.variant-fill-qty').value=2;click('createProductVariant');
    val('productionVariant',productVariants[1].id);showTab('calc');click('startProduction');
    val('productionUnits',20);click('saveProduction');empacar();precio(production[1].productName);
    showTab('control');openLotCostDetail(production[1].id);click('detailSell');
    return {producto:production[1].productName,seleccionado:el('saleProduct').value};
    """), 'preseleccionar la composición del lote', lambda x:x['producto']==x['seleccionado']

@case
def control_sin_ingredientes():
    return js("click('startProduction');return {abiertos:drafts.length,aviso:el('toastRoot').textContent}"), 'rechazar producción sin insumos', lambda x:x['abiertos']==0 and 'insuficiente' in x['aviso']

@case
def control_venta_pendiente():
    return js("""
    compras();configurar();producir(20,true);precio(production[0].productName);
    cobrar('A');const antes=sales[0].status;showTab('packing');empacar();
    return {antes,despues:sales[0].status,disponibles:salesInventorySnapshot().totalBags};
    """), 'reservar el pedido al empacar', lambda x:x==dict(antes='pending-production',despues='packed-reserved',disponibles=0)

@case
def respaldo_completo():
    js("""
    compras();configurar();producir(10,true);producir(10,true);reserva(...packs);
    precio(production[0].productName);cobrar('Prueba');
    """)
    with page.expect_download(timeout=3000) as download:
        js("exportData()")
    contents=download.value.path().read_bytes()
    js("clearOperationalTestData();openSettings()")
    page.set_input_files("#importFile",dict(name="datos.json",mimeType="application/json",buffer=contents))
    page.wait_for_function("document.querySelector('#toastRoot').textContent.includes('Respaldo importado')",timeout=3000)
    page.reload()
    return js("""return [production.length,purchases.length,sales.length,salesInventorySnapshot().totalBags,
         sales[0].sourceAllocationsSnapshot.map(x=>x.units)]"""), 'restauración completa al recargar', lambda x:x==[2,6,1,0,[10,10]]

@case
def respaldo_fallo_intermedio():
    return js("""
    compras();producir(20);empacar();
    const previo=JSON.stringify(backupCollections()),datos=JSON.parse(previo);
    datos.recipes[0].name='Otra';datos.purchases=[];datos.packs[0].name='Otro';
    const original=Storage.prototype.setItem;
    Storage.prototype.setItem=function(k,v){
        if(k==='crocantoso_packs')throw new DOMException('Sin espacio','QuotaExceededError');
        return original.call(this,k,v);
    };
    openSettings();
    try{await el('importFile').onchange({target:{files:[new File([JSON.stringify(datos)],'prueba.json')]}})}
    finally{Storage.prototype.setItem=original}
    return [previo===JSON.stringify(backupCollections()),JSON.parse(localStorage.crocantoso_purchases).length,
        localStorage.formulador_recipes===undefined,el('recipeTitle').textContent];
    """), 'revertir compras y receta si falla la escritura del material', lambda x:x==[True,6,True,'Masa base']

@case
def respaldo_parcial_recetas():
    return js("""
    compras();producir(20);empacar();openSettings();
    const file=new File([JSON.stringify([{...recipes[0],name:'Nombre de prueba'}])],'prueba.json');
    await el('importFile').onchange({target:{files:[file]}});
    return [recipes[0].name,purchases.length,production.length,salesInventorySnapshot().totalBags];
    """), 'cambiar recetas conservando los datos operativos', lambda x:x==['Nombre de prueba',6,1,1]

@case
def respaldo_moderno_truncado():
    return js("""
    compras();openSettings();
    const file=new File([JSON.stringify({version:18,recipes,purchases:[]})],'parcial.json');
    await el('importFile').onchange({target:{files:[file]}});
    return purchases.length;
    """), 'rechazar una exportación incompleta de la versión actual', lambda x:x==6

@case
def materiales_tres_compras():
    js("""
    compras();producir(60);empacar();
    for(const letra of ['B','C']){
        const nuevos=packs.slice(0,2).map(p=>({...p,id:uid(),name:p.name+letra}));
        packs.push(...nuevos);reserva(...nuevos);
    }
    """)
    page.reload()
    return js("return packs.map(packUsedCount)"), 'conservar los consumos individuales tras recargar', lambda x:x==[1]*6

@case
def producto_sin_precio():
    return js("""
    compras();producir(20);empacar();precio(production[0].productName);
    configurar();producir(20,true);empacar();
    openLotCostDetail(production[1].id);click('detailSell');
    return [!!el('checkout'),el('toastRoot').lastChild.textContent];
    """), 'impedir que caja venda otro producto por omisión', lambda x:not x[0] and 'Mini · Queso' in x[1]

@case
def test_datos_compartidos():
    js("compras();producir(20);empacar();precio(production[0].productName)")
    otra=page.context.new_page()
    otra.goto(url)
    otra.wait_for_function("!document.querySelector('#writeNotice').classList.contains('hidden')",timeout=3000)
    js("cobrar('A')")
    bloqueada=otra.evaluate("document.querySelector('main').inert")
    page.close()
    otra.reload()
    otra.wait_for_function("canWrite",timeout=3000)
    return [bloqueada,otra.evaluate("sales[0].customerName")], 'desbloquear al cerrar la primera y recargar', lambda x:x==[True,'A']

with sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path=shutil.which('chromium') or shutil.which('google-chrome'))
    print('Chromium',browser.version)
    failures=0
    for fn in cases:
        context=browser.new_context(timezone_id='America/Santiago',locale='es-CL',service_workers='block')
        page=context.new_page()
        page.context.route('**/*',lambda r: r.fulfill(body=html,content_type='text/html; charset=utf-8') if r.request.url==url else r.abort())
        page.on('dialog',lambda d:d.accept())
        errors=[]
        page.on('pageerror',lambda e:errors.append(str(e)))
        try:
            page.goto(url)
            observed,expected,check=fn()
            passed=check(observed) and not errors
            print('OK' if passed else 'FALLO',fn.__name__,'| Se esperaba',expected,'| Resultado',json.dumps(observed,ensure_ascii=False))
            if errors: print('Errores del navegador',errors)
            failures+=int(not passed)
        except Exception as exc:
            failures+=1
            print('REVISAR',fn.__name__,exc,errors)
        finally:
            context.close()
    browser.close()
    print(f'{failures} de {len(cases)} casos fallaron')
    sys.exit(int(failures>0))
