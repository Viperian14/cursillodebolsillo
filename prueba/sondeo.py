import sys, datetime as dt
sys.path.insert(0, 'scripts')
import actualizar_actuales as aa
casos = [('IPC final de España, noviembre', '2026-12-12'), ('EPA, paro 3T', '2026-10-27'),
         ('Producción industrial de la zona euro, septiembre', '2026-11-13'), ('Ventas minoristas de Canadá, septiembre', '2026-11-20'),
         ('Pedidos de bienes duraderos de EE. UU., octubre', '2026-12-03'), ('Índice manufacturero Empire State (Nueva York), noviembre', '2026-11-16'),
         ('Índice manufacturero de la Fed de Filadelfia, noviembre', '2026-11-19'), ('Decisión de tipos del Banco de Canadá', '2026-12-10'),
         ('Decisión de tipos del Banco de Canadá', '2026-12-11')]
for ev, d in casos:
    e = {'d': d, 'ev': ev, 'fc': '', 'h': '14:30'}
    try:
        print('==', ev, d, '→', aa.intentar(e))
    except Exception as ex:
        print('==', ev, 'ERROR', repr(ex)[:300])
