"""Escenas vectoriales para los espacios libres de Guerra Naval."""
import math
import tkinter as tk

NOCHE = "#061928"
ORO = "#ffcb70"


class Costa(tk.Canvas):
    """El paisaje se adapta al espacio que dejen los controles."""
    def __init__(self, padre):
        super().__init__(padre, height=1, width=1, bg=NOCHE, highlightthickness=0)
        self.pack(fill="both", expand=True)
        self.bind("<Configure>", self.paisaje)
        self.fase = 0
        self.after(80, self.animar)

    def paisaje(self, e):
        self.delete("all")
        w, h = e.width, e.height
        if h < 18:
            return
        y = int(h*.71)
        k = min(1.65, h/128, w/750)
        for j in range(32):
            color = "#%02x%02x%02x" % (6+j//3, 25+j*2, 40+j*2)
            self.create_rectangle(0,y*j/32,w,y*(j+1)/32+1,fill=color,outline="")
        for i in range(45):
            x, a = (i*193)%w, (i*59)%max(1,y-5)
            self.create_line(x,a,x+2,a,fill="#729eac")
        self.create_oval(.75*w-27*k,y-59*k,.75*w+27*k,y-5*k,fill="#ffda97",outline="")
        self.create_polygon(0,y,0,y-18*k,.07*w,y-27*k,.18*w,y,.27*w,y-8*k,
                            .39*w,y,w*.86,y,w*.94,y-20*k,w,y-12*k,w,y,fill="#09273b")
        x = .078*w
        self.create_polygon(x-11*k,y-18*k,x-6*k,y-62*k,x+6*k,y-62*k,x+11*k,y-18*k,fill="#e1e8da")
        self.create_rectangle(x-8*k,y-44*k,x+8*k,y-34*k,fill="#df6750",outline="")
        self.create_rectangle(x-7*k,y-71*k,x+7*k,y-61*k,fill=ORO,outline="")
        self.create_polygon(x-12*k,y-71*k,x,y-81*k,x+12*k,y-71*k,fill="#ef7457")
        self.create_polygon(x+7*k,y-68*k,x+140*k,y-84*k,x+140*k,y-49*k,x+7*k,y-64*k,
                            fill="#ffeab5",stipple="gray12")
        self.create_rectangle(0,y,w,h,fill="#093449",outline="")
        for i in range(78):
            x = (i*149)%w
            a = y+(i*37)%max(1,h-y)
            self.create_line(x,a,x+8+i%35,a,fill="#daab73" if abs(x-.75*w)<24*k else "#176075")
        for i,(pos,escala) in enumerate(((.29,.7),(.52,1.05),(.82,.54))):
            x, a, s = pos*w, y+escala*13*k, escala*k
            def forma(color,*coords):
                self.create_polygon(*[(x if j%2==0 else a)+v*s for j,v in enumerate(coords)],
                                    fill=color,tags=f"vela{i}")
            forma("#041726",-61,-15,66,-15,44,0,-47,0)
            forma("#f4815e",-57,-12,59,-12,54,-9,-54,-9)
            forma("#e5e3c9",-4,-17,-4,-76,-51,-17)
            forma("#70c9c6",2,-17,2,-64,48,-17)
            forma(ORO,-4,-78,19,-74,-4,-69)
            forma("#8ddcd5",-79,1,55,1,29,3,-49,3)

    def animar(self):
        for i in range(3):
            self.move(f"vela{i}",0,.32*math.cos(self.fase+i*2))
        self.fase += .16
        self.after(80,self.animar)


class Radio(tk.Canvas):
    def __init__(self, padre):
        super().__init__(padre,width=800,height=30,highlightthickness=0,bg=NOCHE)
        self.tarea = None

    def emitir(self, texto, propia):
        if self.tarea:
            self.after_cancel(self.tarea)
        self.delete("all")
        tono = "#83e8da" if propia else ORO
        x = 400
        self.create_text(x,15,text=texto,fill=tono,font=("Segoe UI",-16,"bold"),tags="voz")
        a,_,b,_ = self.bbox("voz")
        self.create_rectangle(a-17,1,b+17,29,fill="#12344c",outline="",tags="fondo")
        self.tag_lower("fondo")
        for lado in (-1,1):
            for j in range(4):
                u = x+lado*(b-x+23+j*5)
                self.create_line(u,10,u,20,fill=tono,width=3,tags=f"onda{j}")
        def paso(n):
            if n == 100:
                self.delete("all")
                self.tarea = None
                return
            objetivo = (1 if propia else -1)*95*(max(0,8-n)/8)**2
            self.move("all",objetivo+400-self.coords("voz")[0],0)
            for j in range(4):
                for item in self.find_withtag(f"onda{j}"):
                    u = self.coords(item)[0]
                    alto = 3+8*abs(math.sin(n*.31+j))
                    self.coords(item,u,15-alto,u,15+alto)
            self.tarea = self.after(55,paso,n+1)
        paso(0)


def premiacion(padre, ganador, victoria):
    c = tk.Canvas(padre,width=400,height=235,bg="#09263b",highlightthickness=2,
                  highlightbackground=ORO, cursor="hand2")
    c.place(relx=.5,rely=.45,anchor="center")
    c.bind("<Button-1>",lambda e:c.destroy())
    for x in (142,206):
        c.create_oval(x,36,x+52,86,outline="#e7a337",width=6,tags="copa")
    c.create_rectangle(193,81,207,110,fill="#dc9033",outline="",tags="copa")
    c.create_polygon(159,28,241,28,233,72,220,88,200,96,180,88,167,72,
                     fill="#ffbf41",outline="#ffe692",width=3,tags="copa")
    c.create_polygon(166,33,178,33,186,83,173,70,fill="#ffe894",tags="copa")
    c.create_text(201,57,text="★",font=("Segoe UI",-31),fill="#fff5cb",tags="copa")
    c.create_rectangle(170,106,230,117,fill=ORO,outline="",tags="copa")
    c.create_text(200,143,text="¡VICTORIA!" if victoria else "FIN DE LA PARTIDA",
                  font=("Segoe UI",-23,"bold"),fill=ORO)
    c.create_text(200,176,text=ganador,font=("Segoe UI",-19,"bold"),fill="white")
    c.create_text(200,213,text="Haz clic para ver los tableros",font=("Segoe UI",-14),fill="#9fd8df")
    for i in range(42):
        x = 10+(i*43)%105
        if i%2:
            x=400-x
        y = (i*53)%225
        c.create_line(x,y,x+4,y+6,width=3,fill=(ORO,"#79ead7","#ff8364")[i%3],tags="papel")
    def paso(n):
        c.move("copa",0,math.cos(n*.17)*.75)
        for item in c.find_withtag("papel"):
            c.move(item,math.sin(n*.14+item),2+item%3)
            if c.coords(item)[1]>235:
                c.move(item,0,-245)
        if n<120:
            c.after(33,paso,n+1)
        else:
            c.destroy()
    paso(0)

class AvisoKraken(tk.Canvas):
    """Tarjeta animada sobre la cabecera. Un clic la descarta."""
    estilos = {
        "alarma": ("¡El Kraken ha despertado!", "#cea6ff", "Apunta a su zona morada para derrotarlo."),
        "regreso": ("¡El Kraken ha vuelto!", "#cea6ff", "Vuelve a buscar su zona morada."),
        "ataque": ("¡Ataque de tinta!", "#ffa67b", ""),
        "derrota": ("¡Kraken derrotado!", ORO, "¡La flota vuelve a navegar en calma!"),
        "huye": ("El Kraken se sumerge", "#7ce6dc", "Sus tentáculos desaparecen bajo las olas."),
    }

    def __init__(self, padre):
        super().__init__(padre, width=470, height=88, bg="#101e39",
                         highlightthickness=2, cursor="hand2")
        self.pendientes = []
        self.reloj = None
        self.bind("<Button-1>", lambda e: self.siguiente())

    def anunciar(self, tipo, detalle=""):
        self.pendientes.append((tipo, detalle))
        if self.reloj is None:
            self.siguiente()

    def siguiente(self):
        if self.reloj is not None:
            self.after_cancel(self.reloj)
            self.reloj = None
        if not self.pendientes:
            self.place_forget()
            return
        self.tipo, detalle = self.pendientes.pop(0)
        titulo, self.tono, ayuda = self.estilos[self.tipo]
        self.delete("all")
        self.configure(highlightbackground=self.tono)
        self.create_oval(-10,-23,114,111,fill="#203557",outline="")
        self.create_text(125,29,text=titulo,anchor="w",fill=self.tono,font=("Segoe UI",-23,"bold"))
        self.create_text(125,60,text=detalle or ayuda,anchor="w",fill="#f2f7ff",font=("Segoe UI",-15))
        self.create_text(455,12,text="×",fill="#b5cee7",font=("Segoe UI",-19))
        tk.Misc.tkraise(self)
        self.animar(0)

    def animar(self, n):
        if n == 66:
            self.reloj = None
            self.siguiente()
            return
        entrada = max(0, 1-n/7, (n-58)/7)
        self.place(relx=.5, y=4-int(100*entrada**2), anchor="n")
        self.delete("pulpo")
        t = n*.23
        x = 53 + 3*math.sin(t*.7)
        y = 35 + 3*math.sin(t)
        if self.tipo in ("huye","derrota"):
            y += max(0,n-32)*1.6
        def oval(a,b,r,s,color):
            self.create_oval(a-r,b-s,a+r,b+s,fill=color,outline="",tags="pulpo")
        def linea(*pts,color,ancho):
            self.create_line(*pts,fill=color,width=ancho,smooth=True,capstyle="round",tags="pulpo")
        for j in range(9):
            u = 9+(j*37)%89
            v = 87-(n*1.7+j*29)%85
            if self.tipo=="derrota":
                self.create_text(u,v,text="✦",fill=ORO,tags="pulpo")
            else:
                self.create_oval(u-2,v-2,u+2,v+2,outline="#67bfdd",tags="pulpo")
        for lado in (-1,1):
            for j in range(4):
                u = x+lado*(7+11*j)
                v = y+34-j*5+6*math.sin(t+j+lado)
                linea(x+lado*9,y+9,u-lado*6,y+33,u+lado*5,v-7,
                      color="#ab77ef" if j%2 else "#8057d4",ancho=8)
                oval(u+lado*5,v-7,2,2,"#f4c7fa")
        oval(x,y,26,24,"#7140b4")
        oval(x,y-3,24,22,"#ae76ee")
        oval(x-8,y-16,8,3,"#dcafff")
        for lado in (-1,1):
            u = x+lado*11
            if self.tipo=="derrota":
                for k in (-1,1):
                    linea(u-4,y-4*k,u+4,y+4*k,color="#30154d",ancho=3)
            else:
                oval(u,y,8,9,"#fff4eb")
                oval(u+1,y+1,5,6,"#221832")
                oval(u+3,y-2,2,2,"white")
                if self.tipo=="ataque":
                    linea(u+lado*7,y-10,u-lado*6,y-4,color="#35194c",ancho=4)
            oval(u+lado*5,y+10,4,2,"#fca1be")
        oval(x,y+11,4,4+math.sin(t)*2,"#4c225e")
        self.reloj = self.after(32,self.animar,n+1)
