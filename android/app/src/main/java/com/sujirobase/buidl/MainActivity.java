package com.sujirobase.buidl;

import android.Manifest;
import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.res.ColorStateList;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import android.os.Bundle;
import android.os.Handler;
import android.provider.DocumentsContract;
import android.text.Editable;
import android.text.InputType;
import android.text.TextWatcher;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.WindowInsets;
import android.widget.*;
import androidx.core.content.FileProvider;
import androidx.core.view.ViewCompat;
import com.chaquo.python.PyObject;
import org.json.JSONArray;
import org.json.JSONObject;
import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Locale;

public class MainActivity extends Activity {
    private int BG, CARD, ACCENT, TEXT, MUTED;
    private Ui ui;
    private boolean wide, largeText, compact;
    private final List<Button> tabButtons=new ArrayList<>();
    private Button appFolderButton, removeCookiesButton;
    private static final int PAGE_SIZE = 12, PICK_COOKIES = 10, PICK_EXPORT = 11, CAPTURE_COOKIES = 12, PICK_DESTINATION = 13;
    private AppModel model;
    private SharedPreferences prefs;
    private LinearLayout root, content, progressCard, progressActions;
    private TextView status, scanEstimate, counts, cookieLabel, galleryCount, destinationLabel, activityHeading;
    private Button activityLogButton;
    private String spokenState="";
    private ProgressBar progress;
    private EditText url, include, ignore, search;
    private CheckBox allPages, separatePosts, flat, dryRun, recovery;
    private final HashMap<String,EditText> numeric = new HashMap<>();
    private Button resumeButton;
    private int queuePage=0;
    private String queueFilter="Todos";
    private Spinner workers;
    private Button scanButton, allButton, pauseButton, stopButton, selectionButton;
    private LinearLayout galleryList;
    private final Button[] kindButtons=new Button[3];
    private int tab = 0, shownQueue = -1, galleryGeneration = 0, shownRevision = -1, completeGalleryRevision = -1;
    private long lastUiError = 0;
    private boolean destroyed = false;
    private boolean openGalleryWhenReady = false;
    private AlertDialog activeVideoDialog;
    private AlertDialog activeRecoveryDialog;
    private AlertDialog historyClearDialog;
    private boolean videoRendered;
    private final Handler handler = new Handler();
    private final List<View> formControls = new ArrayList<>();
    private final Runnable poll = new Runnable() {
        @Override public void run() { if (!destroyed) { updateStatus(); handler.postDelayed(this, 500); } }
    };

    @Override public void onCreate(Bundle savedInstanceState) {
        Ui.applyTheme(this);
        super.onCreate(savedInstanceState);
        ui=new Ui(this);ui.window(this);BG=ui.bg;CARD=ui.surface;ACCENT=ui.accent;TEXT=ui.text;MUTED=ui.muted;
        model = ((BuidlApplication)getApplication()).model;
        prefs = getSharedPreferences("buidl", MODE_PRIVATE);
        largeText=getResources().getConfiguration().fontScale>=1.3f;
        wide=getResources().getConfiguration().screenWidthDp>=640;
        compact=wide && getResources().getConfiguration().screenHeightDp<520;
        root = column(); root.setBackgroundColor(BG);
        root.setPadding(dp(16), dp(8), dp(16), dp(8));
        root.setOnApplyWindowInsetsListener((view, insets) -> {
            view.setPadding(dp(16) + insets.getSystemWindowInsetLeft(), dp(8) + insets.getSystemWindowInsetTop(),
                    dp(16) + insets.getSystemWindowInsetRight(), dp(8) + insets.getSystemWindowInsetBottom());
            return insets;
        });
        setContentView(root);
        LinearLayout brand = row();
        ImageView symbol = new ImageView(this);
        symbol.setImageDrawable(ui.icon("download",ui.onAccent));
        symbol.setBackground(ui.shape(ACCENT,9,0,0));
        symbol.setPadding(dp(6),dp(6),dp(6),dp(6));
        brand.addView(symbol,new LinearLayout.LayoutParams(dp(36),dp(36)));
        TextView logo = ui.heading("BUIDL",28);
        logo.setTypeface(Typeface.create("sans-serif-black",Typeface.NORMAL));
        logo.setPadding(dp(10),0,0,0);
        brand.addView(logo,weighted());
        Button settings=iconButton("settings","Configurações",this::showSettings);
        Ui.key(settings,"aparencia");
        brand.addView(settings);
        if(!compact)root.addView(brand);
        LinearLayout tabs = wide ? column() : row();
        tabs.setPadding(dp(6),dp(6),dp(6),dp(5));
        tabs.setBackground(ui.shape(CARD,20,0,0));
        String[] labels = {"Início", "Galeria", "Fila", "Histórico"};
        for (int i=0; i<labels.length; i++) {
            final int index=i;
            Button button = button(labels[i],false,() -> showPrimaryTab(index));
            if(i==0)Ui.key(button,"inicio");
            tabButtons.add(button);
            tabs.addView(button,wide ? new LinearLayout.LayoutParams(-1,-2) : weighted());
        }
        ScrollView scroll = new ScrollView(this); scroll.setFillViewport(true); scroll.setVerticalScrollBarEnabled(false);
        content = column(); scroll.addView(content);
        LinearLayout body = wide ? row() : column(); body.setGravity(Gravity.TOP);
        root.addView(body, new LinearLayout.LayoutParams(-1, 0, 1));
        if(wide){
            if(compact){
                brand.removeView(settings);
                tabs.addView(settings);
            }
            ScrollView rail=new ScrollView(this);
            rail.setFillViewport(true);
            rail.addView(tabs);
            LinearLayout.LayoutParams nav=new LinearLayout.LayoutParams(dp(compact?164:190),-1);
            nav.setMargins(0,0,dp(12),0);body.addView(rail,nav);
        }
        LinearLayout main=column();
        body.addView(main,wide?new LinearLayout.LayoutParams(0,-1,1):new LinearLayout.LayoutParams(-1,0,1));
        main.addView(scroll,new LinearLayout.LayoutParams(-1,0,1));
        progressCard = card();
        activityHeading=ui.heading("Atividade",16);progressCard.addView(activityHeading);
        status = text("Iniciando o BUIDL…",15,TEXT);Ui.key(status,"status_download");status.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        progressCard.addView(status);
        scanEstimate=text("",14,MUTED);Ui.key(scanEstimate,"previsao_analise");
        scanEstimate.setVisibility(View.GONE);progressCard.addView(scanEstimate);
        progress = new ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal);
        progress.setProgressTintList(ColorStateList.valueOf(ACCENT));
        progressCard.addView(progress, new LinearLayout.LayoutParams(-1, dp(12)));
        counts = text("", 11, MUTED); progressCard.addView(counts);
        selectionButton = button("Baixar selecionados", true, () -> download(false));
        Ui.key(selectionButton,"baixar_selecionados"); selectionButton.setTextSize(18);
        selectionButton.setTypeface(Typeface.DEFAULT_BOLD);
        selectionButton.setMinHeight(dp(56));
        selectionButton.setCompoundDrawablePadding(dp(10));
        selectionButton.setPadding(dp(12),dp(10),dp(12),dp(10));
        selectionButton.addOnLayoutChangeListener((v,l,t,r,b,ol,ot,or,ob) -> {
            if(r-l!=or-ol)centerSelectionLabel();
        });
        ((LinearLayout.LayoutParams)selectionButton.getLayoutParams()).bottomMargin=dp(12);
        LinearLayout actions = largeText ? column() : row();
        progressActions = actions;
        pauseButton = button("Pausar fila", false, () -> model.call("pause", null));
        stopButton = button("Parar fila", false, () -> model.call("cancel", null));
        actions.addView(pauseButton,largeText ? new LinearLayout.LayoutParams(-1,-2) : weighted()); actions.addView(stopButton,largeText ? new LinearLayout.LayoutParams(-1,-2) : weighted());
        progressCard.addView(actions);
        activityLogButton=button("Ver falhas e atividade",false,this::showLogs);progressCard.addView(activityLogButton);
        main.addView(selectionButton);
        if(compact){
            selectionButton.setTextSize(largeText?14:16);
            ((LinearLayout.LayoutParams)selectionButton.getLayoutParams()).bottomMargin=0;
        }
        if(!wide)root.addView(tabs);
        shownQueue=model.snapshot.optInt("queue_id");
        showTab(savedInstanceState == null ? 0 : savedInstanceState.getInt("tab", 0));
        handler.post(poll);
    }

    @Override protected void onSaveInstanceState(Bundle out) { saveForm(); out.putInt("tab", tab); super.onSaveInstanceState(out); }
    @Override protected void onPause() { saveForm(); super.onPause(); }
    @Override protected void onDestroy() { destroyed=true; if(coverageDialog!=null)coverageDialog.dismiss(); if(activeVideoDialog!=null)activeVideoDialog.dismiss(); galleryGeneration++; handler.removeCallbacks(poll); super.onDestroy(); }

    private int dp(int n) { return Math.round(n * getResources().getDisplayMetrics().density); }
    private LinearLayout column() { LinearLayout l=new LinearLayout(this); l.setOrientation(LinearLayout.VERTICAL); return l; }
    private LinearLayout row() { LinearLayout l=new LinearLayout(this); l.setGravity(Gravity.CENTER_VERTICAL); return l; }
    private LinearLayout.LayoutParams weighted() { LinearLayout.LayoutParams p=new LinearLayout.LayoutParams(0,-2,1); p.setMargins(dp(2),0,dp(2),0); return p; }
    private GradientDrawable background(int color) { return ui.shape(color,18,0,0); }
    private LinearLayout card() { LinearLayout l=column();l.setPadding(dp(16),dp(14),dp(16),dp(14));l.setBackground(background(CARD));LinearLayout.LayoutParams p=new LinearLayout.LayoutParams(-1,-2);p.setMargins(0,dp(8),0,dp(8));l.setLayoutParams(p);return l; }
    private TextView text(String value,int size,int color) { return ui.text(value,size,color); }
    private Button button(String label,boolean primary,Runnable action) { return ui.button(label,primary,action); }
    private EditText field(String hint,String value) { return ui.field(hint,value); }
    private CheckBox checkbox(String label,boolean checked) { return ui.checkbox(label,checked); }
    private void showAppearance() {
        new AlertDialog.Builder(this).setTitle("Aparência").setSingleChoiceItems(new String[]{"Automático (sistema)","Claro","Escuro"},prefs.getInt("appearance",2),(dialog,which) -> {
            saveForm();prefs.edit().putInt("appearance",which).apply();dialog.dismiss();recreate();
        }).setNegativeButton("Voltar",null).show();
    }
    private void section(LinearLayout parent,String title,String icon) {
        TextView heading=ui.heading(title,17);heading.setCompoundDrawablesWithIntrinsicBounds(ui.icon(icon,ACCENT),null,null,null);heading.setCompoundDrawablePadding(dp(10));parent.addView(heading);
    }
    private void setText(TextView view,String value) { if(!value.contentEquals(view.getText()))view.setText(value); }

    private void showTab(int next) {
        queueListing=null;
        saveForm(); tab=next; galleryGeneration++; formControls.clear();
        url=null; scanButton=null; allButton=null; resumeButton=null; cookieLabel=null; destinationLabel=null;appFolderButton=null;removeCookiesButton=null;
        galleryList=null;
        content.removeAllViews();
        if(progressCard.getParent()!=null)((ViewGroup)progressCard.getParent()).removeView(progressCard);
        if (tab==0) showDownload(); else if (tab==1) showGallery(); else if(tab==2)showFiles(); else if(tab==3)showQueue(); else if(tab==4)showHistory(); else showDiagnostics();
        if(tab==0)content.addView(progressCard,content.indexOfChild(recents));
        else content.addView(progressCard,0);
        String[] icons={"home","photo","queue","history"};
        for(int i=0;i<tabButtons.size();i++) {
            Button b=tabButtons.get(i);
            boolean selected=i==primaryTabFor(tab);
            int color=selected?ACCENT:TEXT;
            b.setBackground(ui.shape(selected?(ui.dark?0xff42354f:0xffe8dfff):Color.TRANSPARENT,17,0,0));
            b.setTextColor(color);
            b.setPadding(dp(1),dp(6),dp(1),dp(6));
            b.setTextSize(wide?15:13);
            b.setSingleLine(true);
            b.setHorizontallyScrolling(false);
            int navWidth=wide?dp(compact?164:190)-dp(46):dp((getResources().getConfiguration().screenWidthDp-44)/4-7);
            float width=b.getPaint().measureText("Histórico");
            if(width>navWidth)b.setTextSize(android.util.TypedValue.COMPLEX_UNIT_PX,b.getTextSize()*navWidth/width);
            b.setSelected(selected);
            ViewCompat.setStateDescription(b,selected ? "Aba atual" : null);
            b.setCompoundDrawablesWithIntrinsicBounds(wide?ui.icon(icons[i],color):null,wide?null:ui.icon(icons[i],color),null,null);
            b.setCompoundDrawablePadding(dp(4));
        }
        ((ScrollView)content.getParent()).scrollTo(0,0);
        content.setFocusableInTouchMode(true); content.requestFocus();
        content.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
        updateStatus();
    }

    private int primaryTabFor(int internal){
        return internal==2||internal==3 ? 2 : internal==4 ? 3 : internal==5 ? -1 : internal;
    }
    private void showPrimaryTab(int selected){showTab(new int[]{0,1,3,4}[selected]);}

    private Button iconButton(String icon,String description,Runnable action){
        Button b=button("",false,action);
        b.setBackgroundResource(android.R.drawable.list_selector_background);
        b.setContentDescription(description);
        b.setPadding(dp(12),dp(12),dp(12),dp(12));
        b.setCompoundDrawablesWithIntrinsicBounds(ui.icon(icon,TEXT),null,null,null);
        b.setLayoutParams(new LinearLayout.LayoutParams(dp(48),dp(48)));
        return b;
    }

    private void showSettings(){
        new AlertDialog.Builder(this).setTitle("Configurações").setItems(
            new String[]{"Aparência","Pasta de destino","Acesso ao fórum","Meus arquivos","Retomar sessão","Diagnóstico e cache"},
            (dialog,index) -> {
                if(index==0)showAppearance();
                else if(index==3)showTab(2);
                else if(index==4)offerRecovery();
                else if(index==5)showTab(5);
                else {
                    showTab(0);
                    LinearLayout panel=index==1?destinationPanel:accessPanel;
                    View parent=(View)panel.getParent();
                    parent.setVisibility(View.VISIBLE);
                    panel.post(() -> ((ScrollView)content.getParent()).smoothScrollTo(0,parent.getTop()+panel.getTop()));
                }
            }).show();
    }

    private LinearLayout destinationPanel,accessPanel,recents,activePanel;
    private ImageView activeCover;
    private Button activePause;
    private TextView activeName,percent,speed;
    private ProgressBar activeProgress;
    private long lastBytes, sampleTime;
    private int activeQueue=-1;
    private boolean isPaused;

    private void addTransferPanel(){
        activePanel=column();Ui.key(activePanel,"em_andamento");
        TextView title=ui.heading("Em andamento",22);
        title.setPadding(0,dp(20),0,dp(10));activePanel.addView(title);
        LinearLayout transfer=row();
        transfer.setPadding(dp(10),dp(10),dp(8),dp(10));
        transfer.setBackground(background(CARD));
        transfer.setOnClickListener(v -> showTab(3));
        transfer.setContentDescription("Abrir fila de downloads");
        activeCover=new ImageView(this);
        activeCover.setClipToOutline(true);activeCover.setBackground(ui.shape(ui.field,11,0,0));
        if(!largeText)transfer.addView(activeCover,new LinearLayout.LayoutParams(dp(94),dp(86)));
        LinearLayout details=column();details.setPadding(dp(12),0,0,0);
        LinearLayout top=row();
        activeName=ui.heading("",16);
        activeName.setMaxLines(2);activeName.setEllipsize(android.text.TextUtils.TruncateAt.END);
        top.addView(activeName,weighted());
        activePause=iconButton("pause","Pausar fila",() -> model.call("pause",null));
        Ui.key(activePause,"pausa_rapida");
        top.addView(activePause);
        details.addView(top);
        activeProgress=new ProgressBar(this,null,android.R.attr.progressBarStyleHorizontal);
        activeProgress.setProgressTintList(ColorStateList.valueOf(ACCENT));
        activeProgress.setProgressBackgroundTintList(ColorStateList.valueOf(ui.field));
        activeProgress.setScaleY(2.4f);
        details.addView(activeProgress,new LinearLayout.LayoutParams(-1,dp(12)));
        LinearLayout info=largeText?column():row();percent=text("",14,TEXT);speed=text("",14,TEXT);
        info.addView(percent,largeText?new LinearLayout.LayoutParams(-1,-2):weighted());info.addView(speed);details.addView(info);
        transfer.addView(details,weighted());activePanel.addView(transfer);
        content.addView(activePanel);activeQueue=-1;sampleTime=0;
    }

    private void updateTransfer(JSONObject snapshot,int done,int total){
        if(tab!=0)return;
        String state=snapshot.optString("state");
        boolean paused=state.equals("paused");
        boolean visible=paused || state.equals("downloading");
        activePanel.setVisibility(visible?View.VISIBLE:View.GONE);
        if(!visible){sampleTime=0;return;}
        int queue=snapshot.optInt("queue_id");
        if(queue!=activeQueue || isPaused!=paused){
            activeQueue=queue;isPaused=paused;
            activePause.setContentDescription(paused?"Continuar fila":"Pausar fila");
            activePause.setCompoundDrawablesWithIntrinsicBounds(ui.icon(paused?"play":"pause",ACCENT),null,null,null);
            sampleTime=0;
        }
        setText(activeName,snapshot.optString("title"));
        Bitmap thumb=model.thumbnails.get(queue+":"+snapshot.optInt("cover_index"));
        if(thumb==null){activeCover.setScaleType(ImageView.ScaleType.CENTER);activeCover.setImageDrawable(ui.icon("download",ACCENT));}
        else {activeCover.setScaleType(ImageView.ScaleType.CENTER_CROP);activeCover.setImageBitmap(thumb);}
        int pct=total==1 && done==0?snapshot.optInt("single_pct"):100*done/Math.max(1,total);
        activeProgress.setIndeterminate(total==0);
        activeProgress.setProgress(pct);
        setText(percent,pct+"%");
        long now=android.os.SystemClock.elapsedRealtime(),bytes=snapshot.optLong("transferred");
        if(paused)setText(speed,"Pausado");
        else if(sampleTime==0 || bytes<lastBytes)setText(speed,done+" / "+total);
        else if(now-sampleTime<950)return;
        else {
            double rate=1000.0*(bytes-lastBytes)/(now-sampleTime);
            setText(speed,rate>=1000000?String.format(Locale.getDefault(),"%.1f MB/s",rate/1000000):Math.round(rate/1000)+" kB/s");
        }
        sampleTime=now;lastBytes=bytes;
    }

    private int recentQueue=-1;
    private String recentState="";

    private void showDownload() {
        TextView heading=ui.heading("Novo download",largeText?23:36);
        heading.setPadding(0,dp(18),0,dp(18));
        content.addView(heading);
        LinearLayout link=row();
        link.setBackground(ui.shape(ui.field,14,0,0));
        url=field(largeText?"Cole o link":"Cole o link do tópico",prefs.getString("url",""));
        Ui.key(url,"url_thread");
        url.setInputType(InputType.TYPE_CLASS_TEXT|InputType.TYPE_TEXT_VARIATION_URI);
        url.setCompoundDrawablesWithIntrinsicBounds(ui.icon("link",MUTED),null,null,null);
        url.setCompoundDrawablePadding(dp(10));
        url.setTextSize(17);
        url.setBackground(null);
        url.setContentDescription("Link do tópico");
        link.addView(url,weighted());
        Button paste=iconButton("paste","Colar link",() -> {
            android.content.ClipboardManager clipboard=getSystemService(android.content.ClipboardManager.class);
            android.content.ClipData data=clipboard.getPrimaryClip();
            if(data!=null && data.getItemCount()>0){
                url.setText(data.getItemAt(0).coerceToText(this).toString().trim());
                url.setSelection(url.length());
            }else message("Nenhum link copiado.");
        });
        link.addView(paste);
        formControls.add(paste);
        content.addView(link);
        scanButton=button("Analisar link",true,() -> startScan(false,false));
        Ui.key(scanButton,"analisar_thread");
        scanButton.setTextSize(19);scanButton.setTypeface(Typeface.DEFAULT_BOLD);
        scanButton.setMinHeight(dp(56));
        LinearLayout.LayoutParams mainAction=new LinearLayout.LayoutParams(-1,-2);
        mainAction.setMargins(0,dp(16),0,dp(8));
        content.addView(scanButton,mainAction);
        allButton=button("Baixar tudo",false,() -> startScan(false,true));
        allButton.setTextColor(ACCENT);allButton.setTextSize(18);
        allButton.setBackground(ui.shape(Color.TRANSPARENT,14,ACCENT,2));
        content.addView(allButton);
        resumeButton=button("Retomar tarefas",false,this::offerRecovery);
        Ui.key(resumeButton,"retomar_tarefas");
        resumeButton.setVisibility(View.GONE);
        content.addView(resumeButton);
        allPages=checkbox("Buscar em todas as páginas",prefs.getBoolean("all_pages",true));

        LinearLayout destinationCard=card(); section(destinationCard,"Pasta de destino","folder");
        destinationLabel=text("",15,TEXT); Ui.key(destinationLabel,"pasta_destino"); destinationCard.addView(destinationLabel);
        Button chooseFolder=button("Escolher pasta de destino",false,() -> {
            if(model.pending || model.engine==null || model.snapshot.optBoolean("busy")) { message("Aguarde a operação atual."); return; }
            Intent pick=new Intent(Intent.ACTION_OPEN_DOCUMENT_TREE).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION|Intent.FLAG_GRANT_WRITE_URI_PERMISSION|Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION);
            String previous=model.snapshot.optString("destination");
            if(android.os.Build.VERSION.SDK_INT>=26 && !previous.isEmpty())pick.putExtra(DocumentsContract.EXTRA_INITIAL_URI,Uri.parse(previous));
            startActivityForResult(pick,PICK_DESTINATION);
        }); Ui.key(chooseFolder,"escolher_pasta_destino"); destinationCard.addView(chooseFolder); formControls.add(chooseFolder);
        appFolderButton=button("Usar pasta do aplicativo",false,() -> {
            if(model.pending || model.snapshot.optBoolean("busy")) { message("Aguarde a operação atual."); return; }
            model.call("set_destination",unused -> updateStatus(),"");
        }); Ui.key(appFolderButton,"usar_pasta_app"); destinationCard.addView(appFolderButton); formControls.add(appFolderButton);
        destinationCard.addView(text("Sua escolha é lembrada. Arquivos anteriores não são movidos.",14,MUTED));
        destinationPanel=destinationCard;
        LinearLayout cookies=card(); section(cookies,"Acesso ao fórum","shield");
        cookieLabel=text("",14,MUTED); cookies.addView(cookieLabel);
        Button capture=button("Capturar cookies",false,() -> {
            if(model.pending || model.engine==null || model.snapshot.optBoolean("busy")) { message("Aguarde a operação atual."); return; }
            startActivityForResult(new Intent(this,CookieCaptureActivity.class),CAPTURE_COOKIES);
        });
        Ui.key(capture,"capturar_cookies"); cookies.addView(capture); formControls.add(capture);
        cookies.addView(text("Entre no SimpCity no navegador de login do BUIDL e toque em Pronto.",14,MUTED));
        LinearLayout cookieActions=column();
        Button importButton=button("Importar cookies.txt",false,() -> {
            if (model.snapshot.optBoolean("busy")) { message("Aguarde a operação terminar."); return; }
            Intent intent=new Intent(Intent.ACTION_OPEN_DOCUMENT).setType("*/*").addCategory(Intent.CATEGORY_OPENABLE);
            startActivityForResult(intent,PICK_COOKIES);
        });
        removeCookiesButton=button("Remover sessão salva",false,() -> new AlertDialog.Builder(this).setMessage("Remover os cookies salvos neste aplicativo?")
                .setPositiveButton("Remover",(d,w) -> model.call("remove_cookies",r -> {
                    android.webkit.CookieManager.getInstance().removeAllCookies(removed -> {
                        android.webkit.CookieManager.getInstance().flush();
                        android.webkit.WebStorage.getInstance().deleteAllData();
                        message("Cookies salvos removidos.");
                    });
                }))
                .setNegativeButton("Voltar",null).show());
        cookieActions.addView(importButton); cookieActions.addView(removeCookiesButton); cookies.addView(cookieActions);
        formControls.add(importButton);formControls.add(removeCookiesButton);
        accessPanel=cookies;

        LinearLayout options=column();
        options.addView(allPages);
        flat=checkbox("Pasta única",prefs.getBoolean("flat",false));options.addView(flat);
        dryRun=checkbox("Somente simular (não salva arquivos)",prefs.getBoolean("dry_run",false));options.addView(dryRun);
        recovery=checkbox("Salvar sessão para retomada",prefs.getBoolean("recovery",true));options.addView(recovery);
        CheckBox reuse=checkbox("Verificar e reutilizar arquivos concluídos",true);reuse.setEnabled(false);options.addView(reuse);
        numeric.clear();
        String[][] fields={{"connections","Conexões por arquivo (1–8)","2"},{"retries","Novas tentativas (0–10)","3"},{"max_pages","Páginas quando Todas desativado","3"},{"delay","Intervalo entre páginas (segundos)","1"},{"rate","Limite total (MiB/s, 0 = sem limite)","0"}};
        for(String[] spec:fields){EditText field=field(spec[2],prefs.getString(spec[0],spec[2]));field.setInputType(InputType.TYPE_CLASS_NUMBER|InputType.TYPE_NUMBER_FLAG_DECIMAL);Ui.key(field,spec[0]);options.addView(ui.label(spec[1],field));options.addView(field);numeric.put(spec[0],field);formControls.add(field);}
        separatePosts=checkbox("Separar pastas por post",prefs.getBoolean("separate_posts",false));options.addView(separatePosts);
        workers=new Spinner(this);Ui.key(workers,"downloads_simultaneos");ui.spinner(workers,new String[]{"1 arquivo por vez","2 arquivos por vez","3 arquivos por vez","4 arquivos por vez","5 arquivos por vez","6 arquivos por vez","7 arquivos por vez","8 arquivos por vez","9 arquivos por vez","10 arquivos por vez","11 arquivos por vez","12 arquivos por vez","13 arquivos por vez","14 arquivos por vez","15 arquivos por vez","16 arquivos por vez"});
        workers.setSelection(Math.max(0,Math.min(15,prefs.getInt("workers",2)-1)));options.addView(ui.label("Downloads simultâneos",workers));options.addView(workers);
        include=field("Ex.: .jpg, .mp4",prefs.getString("include",""));Ui.key(include,"incluir_arquivos");
        ignore=field("Ex.: .zip",prefs.getString("ignore",""));Ui.key(ignore,"ignorar_arquivos");
        options.addView(ui.label("Incluir apenas (opcional)",include));options.addView(include);
        options.addView(ui.label("Ignorar (opcional)",ignore));options.addView(ignore);
        options.addView(text("Separe os filtros por vírgula. Deixe vazio para aceitar todos.",14,MUTED));
        boolean expanded=prefs.getBoolean("advanced_expanded",false);
        options.setVisibility(expanded ? View.VISIBLE : View.GONE);
        Button toggle=button("Opções avançadas",false,() -> {});
        Ui.key(toggle,"opcoes_avancadas");
        toggle.setBackground(ui.shape(CARD,14,0,0));
        toggle.setGravity(Gravity.START|Gravity.CENTER_VERTICAL);
        toggle.setCompoundDrawablePadding(dp(12));
        toggle.setCompoundDrawablesWithIntrinsicBounds(ui.icon("sliders",TEXT),null,ui.icon(expanded?"up":"down",TEXT),null);
        ViewCompat.setStateDescription(toggle,expanded ? "Expandido" : "Recolhido");
        toggle.setOnClickListener(v -> {
            boolean show=options.getVisibility()!=View.VISIBLE;
            options.setVisibility(show ? View.VISIBLE : View.GONE);
            toggle.setCompoundDrawablesWithIntrinsicBounds(ui.icon("sliders",TEXT),null,ui.icon(show?"up":"down",TEXT),null);
            ViewCompat.setStateDescription(toggle,show ? "Expandido" : "Recolhido");
            prefs.edit().putBoolean("advanced_expanded",show).apply();
        });
        LinearLayout.LayoutParams advancedLayout=new LinearLayout.LayoutParams(-1,-2);
        advancedLayout.setMargins(0,dp(10),0,dp(6));
        content.addView(toggle,advancedLayout);
        content.addView(options);
        LinearLayout settingsPanel=column();
        settingsPanel.addView(destinationPanel);settingsPanel.addView(accessPanel);
        settingsPanel.setVisibility(View.GONE);
        content.addView(settingsPanel);
        addTransferPanel();
        recents=column();
        recentQueue=-1;recentState="";
        content.addView(recents);
        formControls.add(flat);formControls.add(dryRun);formControls.add(recovery);formControls.add(url);formControls.add(allPages);formControls.add(separatePosts);formControls.add(workers);formControls.add(include);formControls.add(ignore);
    }

    private void refreshRecents(JSONObject snapshot){
        if(tab!=0 || model.engine==null || recents==null)return;
        String state=snapshot.optString("state");
        int queue=snapshot.optInt("queue_id");
        if(recentQueue==queue && recentState.equals(state))return;
        recentQueue=queue;recentState=state;
        LinearLayout panel=recents;
        model.io.execute(() -> {
            String result;
            try {result=model.engine.callAttr("history_json").toString();}
            catch(Exception error){return;}
            handler.post(() -> renderRecents(panel,queue,state,snapshot,result));
        });
    }

    private void renderRecents(LinearLayout panel,int queue,String state,JSONObject snapshot,String result){
        if(destroyed)return;
        if(tab!=0 || panel!=recents || recentQueue!=queue || !recentState.equals(state))return;
        panel.removeAllViews();
        try {
            JSONArray history=new JSONArray(result);
            TextView title=ui.heading("Recentes",22);
            title.setPadding(0,dp(23),0,dp(12));
            panel.addView(title);
            LinearLayout list=column();
            list.setBackground(background(CARD));
            panel.addView(list);
            if(history.length()==0){
                TextView empty=text("Seus downloads aparecerão aqui.",15,MUTED);
                empty.setCompoundDrawablesWithIntrinsicBounds(ui.icon("history",ACCENT),null,null,null);
                empty.setCompoundDrawablePadding(dp(14));
                empty.setPadding(dp(18),dp(22),dp(18),dp(22));
                list.addView(empty);
            }
            for(int i=0;i<Math.min(3,history.length());i++){
                JSONObject entry=history.getJSONObject(i);
                if(i>0){View divider=new View(this);divider.setBackgroundColor(ui.field);list.addView(divider,new LinearLayout.LayoutParams(-1,1));}
                LinearLayout item=row();item.setPadding(dp(12),dp(10),dp(12),dp(10));
                ImageView cover=new ImageView(this);
                cover.setBackground(ui.shape(ui.field,10,0,0));cover.setClipToOutline(true);
                Bitmap cached=entry.optString("title").equals(snapshot.optString("title"))?model.thumbnails.get(queue+":0"):null;
                if(cached!=null){cover.setScaleType(ImageView.ScaleType.CENTER_CROP);cover.setImageBitmap(cached);}
                else {cover.setImageDrawable(ui.icon("folder",ACCENT));cover.setScaleType(ImageView.ScaleType.CENTER);}
                item.addView(cover,new LinearLayout.LayoutParams(dp(70),dp(50)));
                TextView label=ui.heading(entry.optString("title"),16);
                label.setPadding(dp(12),0,0,0);
                label.setCompoundDrawablesWithIntrinsicBounds(null,null,ui.icon("next",MUTED),null);
                item.addView(label,weighted());item.setOnClickListener(v -> showTab(4));list.addView(item);
            }
        }catch(org.json.JSONException error){message("Histórico indisponível.");}
    }

    private void saveForm() {
        if (url==null) return;
        SharedPreferences.Editor edit=prefs.edit();
        for(String key:numeric.keySet())edit.putString(key,numeric.get(key).getText().toString());
        edit.putBoolean("flat",flat.isChecked()).putBoolean("dry_run",dryRun.isChecked()).putBoolean("recovery",recovery.isChecked()).apply();
        prefs.edit().putString("url",url.getText().toString()).putBoolean("all_pages",allPages.isChecked())
                .putBoolean("separate_posts",separatePosts.isChecked()).putInt("workers",workers.getSelectedItemPosition()+1)
                .putString("include",include.getText().toString()).putString("ignore",ignore.getText().toString()).apply();
    }
    private JSONArray patterns(String value) { JSONArray out=new JSONArray(); for(String s:value.split(",")) if(!s.trim().isEmpty()) out.put(s.trim()); return out; }
    private String settings() {
        saveForm(); JSONObject o=new JSONObject();
        try { o.put("url",prefs.getString("url","")); o.put("all_pages",prefs.getBoolean("all_pages",true));
            o.put("separate_posts",prefs.getBoolean("separate_posts",false)); o.put("workers",prefs.getInt("workers",2));
            o.put("flat",prefs.getBoolean("flat",false));o.put("dry_run",prefs.getBoolean("dry_run",false));o.put("recovery",prefs.getBoolean("recovery",true));
            for(String key:new String[]{"connections","retries","max_pages","delay","rate"})o.put(key,prefs.getString(key,key.equals("rate")?"0":key.equals("delay")?"1":key.equals("connections")?"2":"3"));
            o.put("include",patterns(prefs.getString("include",""))); o.put("ignore",patterns(prefs.getString("ignore","")));
        } catch(Exception ignored) { } return o.toString();
    }
    private void startServiceAction(Intent intent) {
        if(model.pending || model.snapshot.optBoolean("busy")) { message("Aguarde a operação atual."); return; }
        if(android.os.Build.VERSION.SDK_INT>=33 && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS)!=android.content.pm.PackageManager.PERMISSION_GRANTED)
            requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS},20);
        if(android.os.Build.VERSION.SDK_INT>=26) startForegroundService(intent); else startService(intent);
    }
    private void startScan(boolean force,boolean all) {
        if (!model.pending && !model.snapshot.optBoolean("busy")) openGalleryWhenReady = !all;
        startServiceAction(new Intent(this,DownloadService.class).setAction("scan").putExtra("settings",settings()).putExtra("force",force).putExtra("all",all));
    }
    private void download(boolean all) {
        if(!all && model.selected.isEmpty()) { message("Marque pelo menos um arquivo."); return; }
        JSONArray ids=new JSONArray(); for(int index:model.selected) ids.put(index);
        startServiceAction(new Intent(this,DownloadService.class).setAction("download").putExtra("queue",model.snapshot.optInt("queue_id"))
                .putExtra("indices",all ? "null" : ids.toString()));
    }

    private static String quantity(int count,String one,String many){
        return count+" "+(count==1?one:many);
    }

    private static String totals(JSONObject data){
        return quantity(data.optInt("completed"),"concluído","concluídos")+" · "+
                quantity(data.optInt("skipped"),"ignorado","ignorados")+" · "+
                quantity(data.optInt("failed"),"falha","falhas");
    }

    private String scanDuration(int seconds){
        seconds=Math.max(0,seconds);
        if(seconds<60)return seconds+" s";
        if(seconds<3600)return seconds/60+" min "+seconds%60+" s";
        return seconds/3600+" h "+seconds%3600/60+" min";
    }

    private void updateStatus() {
        JSONObject s=model.snapshot; boolean busy=s.optBoolean("busy") || model.pending;
        refreshRecents(s);
        if(tab==3)refreshQueue(s,busy);
        boolean selecting=tab==1 && model.items.length()>0;
        selectionButton.setVisibility(selecting ? View.VISIBLE : View.GONE);
        String state=s.optString("state");
        status.setAccessibilityLiveRegion(state.equals(spokenState) ? View.ACCESSIBILITY_LIVE_REGION_NONE : View.ACCESSIBILITY_LIVE_REGION_POLITE);spokenState=state;
        setText(status,s.optString("message","Iniciando o BUIDL…"));
        int done=s.optInt("completed")+s.optInt("skipped")+s.optInt("failed"), total=s.optInt("total");
        JSONObject scan=s.optJSONObject("scan_stats");
        int scanPages=scan!=null?scan.optInt("pages",0):0, scanTotal=scan!=null?scan.optInt("pages_total",0):0;
        int scanPage=scan!=null?scan.optInt("page",scanPages):scanPages;
        if(state.equals("scanning")){
            JSONObject estimate=s.optJSONObject("scan_progress");
            int quiet=estimate==null?0:estimate.optInt("quiet_seconds");
            progress.setIndeterminate(scanTotal==0 || quiet>=15);
            if(scanTotal>0 && estimate!=null){
                progress.setMax(100);progress.setProgress(estimate.optInt("percent",0));
                progress.setContentDescription("Análise estimada: "+estimate.optInt("percent",0)+"%, ainda em andamento");
            }else progress.setContentDescription("Analisando links; total de páginas ainda não confirmado");
            String detail="";
            if(estimate!=null){
                detail="Links verificados: "+estimate.optInt("links_done")+" de "+estimate.optInt("links_total")+" descobertos";
                detail+="\nTempo decorrido: "+scanDuration(estimate.optInt("elapsed_seconds"));
                if(estimate.optInt("active_queries")>0)detail+="\nConsultas em paralelo: "+estimate.optInt("active_queries");
                if(quiet>=15)detail+="\nAguardando resposta há "+scanDuration(quiet)+". Previsão em atualização.";
                else if(!estimate.isNull("eta_seconds")){
                    int seconds=estimate.optInt("eta_seconds");
                    String end=android.text.format.DateFormat.getTimeFormat(this).format(new java.util.Date(System.currentTimeMillis()+seconds*1000L));
                    detail+="\nRestante: ~"+scanDuration(seconds)+" · término estimado às "+end;
                }else detail+=scanTotal>0?"\nCalculando previsão…":"\nPrevisão disponível quando o total for confirmado.";
            }
            setText(scanEstimate,detail);scanEstimate.setVisibility(View.VISIBLE);
        }else{
            scanEstimate.setVisibility(View.GONE);
            progress.setIndeterminate(busy && total==0); progress.setMax(Math.max(total,1)); progress.setProgress(done);
            progress.setContentDescription("Progresso: "+done+" de "+quantity(total,"arquivo","arquivos"));
        }
        setText(counts,totals(s));
        status.setTextColor(s.optInt("failed")>0 || state.equals("error") ? ui.error : TEXT);
        updateTransfer(s,done,total);
        boolean activity=busy || total>0 || state.equals("error") || state.equals("failed");
        boolean expandedActivity=tab==3 || busy;
        boolean showHomeStatus=tab==0 && activePanel.getVisibility()!=View.VISIBLE
                && (s.optBoolean("busy") || state.equals("error") || state.equals("failed"));
        boolean showProgress=showHomeStatus || (tab==3 && activity) || (tab==1 && busy);
        progressCard.setVisibility(showProgress ? View.VISIBLE : View.GONE);
        setText(activityHeading,busy?"Em andamento":"Atividade");
        for(View v:new View[]{activityHeading,status})v.setVisibility(expandedActivity ? View.VISIBLE : View.GONE);
        activityLogButton.setVisibility(tab==3 || !busy ? View.VISIBLE : View.GONE);
        String summary=totals(s);
        setText(activityLogButton,expandedActivity ? "Ver falhas e atividade" : (total>0 ? summary : s.optString("message","Atividade"))+"\nVer atividade");
        activityLogButton.setContentDescription((expandedActivity ? "" : s.optString("message")+". "+counts.getText()+". ")+"Ver falhas e atividade");
        activityLogButton.setTextColor(s.optInt("failed")>0 ? ui.error : TEXT);
        progress.setVisibility(expandedActivity && (busy || total>0) ? View.VISIBLE : View.GONE);counts.setVisibility(expandedActivity && total>0 ? View.VISIBLE : View.GONE);
        progressActions.setVisibility(busy ? View.VISIBLE : View.GONE);
        pauseButton.setEnabled(state.equals("downloading")||state.equals("paused"));
        setText(pauseButton,state.equals("paused") ? "Continuar fila" : "Pausar fila"); stopButton.setEnabled(busy);
        pauseButton.setEnabled(state.equals("downloading") || state.equals("paused"));
        if(scanButton!=null) { scanButton.setEnabled(!busy && model.engine!=null); allButton.setEnabled(!busy && model.engine!=null); }
        if(selectionButton!=null) selectionButton.setEnabled(!busy && s.optBoolean("catalog_complete",true) && !model.selected.isEmpty());
        for(View v:formControls) v.setEnabled(!busy && model.engine!=null);
        if(cookieLabel!=null) {setText(cookieLabel,s.optBoolean("cookies") ? "Sessão salva · apenas neste aplicativo" : "Sem sessão salva. Opcional em threads públicas.");cookieLabel.setTextColor(s.optBoolean("cookies") ? ui.success : MUTED);}
        if(destinationLabel!=null) setText(destinationLabel,s.optString("destination_label","Pasta do aplicativo"));
        if(appFolderButton!=null)appFolderButton.setVisibility(s.optString("destination").isEmpty() ? View.GONE : View.VISIBLE);
        if(removeCookiesButton!=null)removeCookiesButton.setVisibility(s.optBoolean("cookies") ? View.VISIBLE : View.GONE);
        if(resumeButton!=null){
            JSONArray saved=s.optJSONArray("recoveries");
            int pending=saved==null?0:saved.length();
            resumeButton.setVisibility(pending>0 && !busy?View.VISIBLE:View.GONE);
            resumeButton.setEnabled(!model.pending && model.engine!=null);
            setText(resumeButton,"Retomar tarefas ("+pending+")");
        }
        int queue=s.optInt("queue_id");
        if (model.selectionQueue != queue) { model.selected.clear();JSONArray chosen=s.optJSONArray("selection");if(chosen!=null)for(int i=0;i<chosen.length();i++)model.selected.add(chosen.optInt(i)); model.page=0; model.selectionQueue=queue; }
        if(shownQueue!=queue) {
            shownQueue=queue;
            if(tab==1) showTab(1);
            else if(queue>0 && state.equals("ready")) showTab(1);
        }
        int revision=s.optInt("catalog_revision");
        if(shownRevision!=revision){
            shownRevision=revision;
            if(tab==1){
                if(galleryList==null && model.items.length()>0)showTab(1);
                else renderGallery();
            }
        }
        if(tab==1 && !busy && s.optBoolean("catalog_complete",true) && completeGalleryRevision!=revision){
            completeGalleryRevision=revision;
            showTab(1);
        }
        if(openGalleryWhenReady && state.equals("scanning") && model.items.length()>0 && tab!=1)showTab(1);
        if (openGalleryWhenReady && state.equals("ready") && !busy) { openGalleryWhenReady=false; if(tab!=1)showTab(1); }
        long uiError=s.optLong("ui_error"); if(uiError>lastUiError) { lastUiError=uiError; message(s.optString("error_message",s.optString("message"))); }
    }

    private void showGallery() {
        if(!model.snapshot.optBoolean("busy") && model.snapshot.optBoolean("catalog_complete",true))
            completeGalleryRevision=model.snapshot.optInt("catalog_revision");

        String title=model.snapshot.optString("title");
        TextView heading=ui.heading(title.isEmpty()?"Galeria":title,compact?(largeText?15:21):largeText?22:32);
        heading.setPadding(0,compact?0:dp(14),0,0);
        if(compact){
            heading.setMaxLines(1);
            heading.setEllipsize(android.text.TextUtils.TruncateAt.END);
            heading.setOnClickListener(v -> message(title));
        }
        Ui.key(heading,"titulo_galeria");
        content.addView(heading);
        if(model.items.length()==0) { LinearLayout empty=card();section(empty,"Uma coleção à sua escolha","grid");empty.addView(text("Analise um tópico para ver as prévias e selecionar os arquivos. A galeria fica guardada ao trocar de aba.",15,MUTED));empty.addView(button("Escolher um tópico",true,() -> showTab(0)));content.addView(empty);return; }

        LinearLayout filters=card();
        search=field("Nome, host ou post",model.query);Ui.key(search,"busca_galeria");filters.addView(ui.label("Buscar na galeria",search));filters.addView(search);
        Spinner type=new Spinner(this); String[] kinds={"Todos","Imagens","Vídeos","Áudios","Arquivos"};
        Ui.key(type,"tipo_arquivo");ui.spinner(type,kinds);
        type.setSelection(Math.max(0,java.util.Arrays.asList(kinds).indexOf(model.kind)));filters.addView(ui.label("Tipo de arquivo",type));filters.addView(type);
        java.util.TreeSet<String> hostSet=new java.util.TreeSet<>();for(int i=0;i<model.items.length();i++)hostSet.add(model.items.optJSONObject(i).optString("host"));
        List<String> hosts=new ArrayList<>();hosts.add("Todos os hosts");hosts.addAll(hostSet);Spinner host=new Spinner(this);Ui.key(host,"host_galeria");ui.spinner(host,hosts.toArray(new String[0]));
        host.setSelection(Math.max(0,hosts.indexOf(model.host)));filters.addView(ui.label("Host",host));filters.addView(host);
        host.setOnItemSelectedListener(new AdapterView.OnItemSelectedListener(){public void onNothingSelected(AdapterView<?> p){}public void onItemSelected(AdapterView<?> p,View v,int n,long id){if(!model.host.equals(hosts.get(n))){model.host=hosts.get(n);model.page=0;renderGallery();}}});
        boolean filtering=prefs.getBoolean("gallery_filters_expanded",false) || !model.query.isEmpty() || !model.kind.equals("Todos");
        filters.setVisibility(filtering ? View.VISIBLE : View.GONE);
        Button filterToggle=iconButton("search","Buscar e filtrar",() -> {});
        Ui.key(filterToggle,"busca_filtros");
        filterToggle.setOnClickListener(v -> {
            boolean show=filters.getVisibility()!=View.VISIBLE;
            filters.setVisibility(show ? View.VISIBLE : View.GONE);
            ViewCompat.setStateDescription(filterToggle,show ? "Expandido" : "Recolhido");
            prefs.edit().putBoolean("gallery_filters_expanded",show).apply();
        });
        galleryCount=text("",compact?14:18,MUTED);
        Ui.key(galleryCount,"contagem_galeria");
        LinearLayout selection=row();
        if(compact){
            content.removeView(heading);
            selection.addView(heading,weighted());
            galleryCount.setMaxWidth(dp(largeText?220:185));
            selection.addView(galleryCount);
        }else selection.addView(galleryCount,weighted());
        selection.addView(filterToggle);
        Button options=iconButton("more","Opções de seleção e atualização",() -> {});
        Ui.key(options,"galeria_opcoes");
        options.setOnClickListener(v -> {
            PopupMenu menu=new PopupMenu(this,options);
            for(String name:new String[]{"Marcar filtro","Desmarcar filtro","Baixar todos","Atualizar tópico","Selecionar post"})menu.getMenu().add(name);
            menu.setOnMenuItemClickListener(item -> { String name=item.getTitle().toString();
                if(name.equals("Marcar filtro")){for(int i:filtered())model.selected.add(i);renderGallery();}
                if(name.equals("Desmarcar filtro")){for(int i:filtered())model.selected.remove(i);renderGallery();}
                if(name.equals("Selecionar post")) {
                    java.util.LinkedHashSet<String> posts=new java.util.LinkedHashSet<>();for(int i:filtered())posts.add(model.items.optJSONObject(i).optString("post"));
                    String[] labels=posts.toArray(new String[0]);new AlertDialog.Builder(this).setTitle("Marcar arquivos do post").setItems(labels,(d,n) -> {for(int i:filtered())if(model.items.optJSONObject(i).optString("post").equals(labels[n]))model.selected.add(i);renderGallery();}).setNegativeButton("Voltar",null).show();
                }
                if(name.equals("Baixar todos"))download(true);
                if(name.equals("Atualizar tópico"))startScan(true,false);
                return true;
            });menu.show();
        });
        selection.addView(options);
        content.addView(selection);
        content.addView(filters);
        LinearLayout chips=row();
        chips.setPadding(0,compact?0:dp(6),0,dp(compact?4:14));
        for(int i=0;i<3;i++){
            final int pos=i;
            Button chip=button(i==1?"Fotos":kinds[i],false,() -> {
                model.kind=kinds[pos];model.page=0;type.setSelection(pos);renderGallery();
            });
            chip.setPadding(dp(2),dp(6),dp(2),dp(6));
            chip.setMinHeight(dp(48));chip.setMinimumHeight(dp(48));
            chip.setTextSize(15);
            chips.addView(chip,weighted());
            kindButtons[i]=chip;
        }
        content.addView(chips);
        galleryList=column(); content.addView(galleryList);
        renderGallery();
        search.addTextChangedListener(new TextWatcher(){ public void beforeTextChanged(CharSequence s,int a,int c,int f){} public void onTextChanged(CharSequence s,int a,int b,int c){ model.query=s.toString(); model.page=0; renderGallery(); } public void afterTextChanged(Editable e){} });
        type.setOnItemSelectedListener(new AdapterView.OnItemSelectedListener(){
            public void onItemSelected(AdapterView<?> p,View v,int pos,long id){ if(!model.kind.equals(kinds[pos])) { model.kind=kinds[pos]; model.page=0; renderGallery(); } }
            public void onNothingSelected(AdapterView<?> p){} });
    }
    private List<Integer> filtered() {
        List<Integer> result=new ArrayList<>(); String query=model.query.toLowerCase(Locale.ROOT);
        for(int i=0;i<model.items.length();i++) { JSONObject item=model.items.optJSONObject(i); if(item==null)continue;
            String text=(item.optString("name")+" "+item.optString("host")+" "+item.optString("post")).toLowerCase(Locale.ROOT);
            if((model.kind.equals("Todos")||model.kind.equals(item.optString("kind"))) && (model.host.equals("Todos os hosts")||model.host.equals(item.optString("host"))) && text.contains(query)) result.add(i);
        } return result;
    }
    private void centerSelectionLabel(){
        int width=selectionButton.getWidth();
        if(width<=0)return;
        float label=selectionButton.getPaint().measureText(selectionButton.getText().toString());
        int inset=Math.max(dp(8),(width-(int)Math.ceil(label)-dp(34))/2-dp(2));
        selectionButton.setPadding(inset,dp(10),inset,dp(10));
    }

    private void updateSelection() {
        model.persistSelection();
        List<Integer> visible=filtered();
        int count=visible.size(), n=model.selected.size(), hidden=n;
        for(int index:visible)if(model.selected.contains(index))hidden--;
        String label=quantity(count,"arquivo","arquivos");
        if(hidden>0)label+=" · "+(compact?hidden+" fora do filtro":
                quantity(hidden,"selecionado fora do filtro","selecionados fora do filtro"));
        galleryCount.setText(label);
        selectionButton.setContentDescription(hidden>0?
                "Baixar "+quantity(n,"arquivo","arquivos")+", incluindo "+hidden+" fora do filtro":null);
        selectionButton.setCompoundDrawablesWithIntrinsicBounds(ui.icon("download",n==0?MUTED:ui.onAccent),null,null,null);
        selectionButton.setText(n==0?"Selecione arquivos":"Baixar "+quantity(n,"arquivo","arquivos"));
        if(hidden>0){
            final int outside=hidden;
            selectionButton.setOnClickListener(v -> new AlertDialog.Builder(this)
                    .setTitle("Seleção fora do filtro")
                    .setMessage(outside+" de "+n+" fora do filtro. Incluir esses arquivos no download?")
                    .setPositiveButton("Baixar "+quantity(n,"arquivo","arquivos"),(dialog,which) -> download(false))
                    .setNegativeButton("Voltar",null).show());
        }else selectionButton.setOnClickListener(v -> download(false));
        centerSelectionLabel();
        selectionButton.setEnabled(!model.selected.isEmpty()&&model.snapshot.optBoolean("catalog_complete",true)&&!model.snapshot.optBoolean("busy")&&!model.pending);
    }
    private void renderGallery() {
        if(galleryList==null || tab!=1)return;
        galleryGeneration++; int generation=galleryGeneration; galleryList.removeAllViews();
        List<Integer> filtered=filtered(); int pages=Math.max(1,(filtered.size()+PAGE_SIZE-1)/PAGE_SIZE); model.page=Math.min(model.page,pages-1);
        LinearLayout navigation=row();
        Button previous=button("←",false,() -> { model.page--; renderGallery(); ((ScrollView)content.getParent()).scrollTo(0,0); }); previous.setEnabled(model.page>0);
        Button next=button("→",false,() -> { model.page++; renderGallery(); ((ScrollView)content.getParent()).scrollTo(0,0); }); next.setEnabled(model.page<pages-1);
        previous.setContentDescription("Página anterior da galeria");next.setContentDescription("Próxima página da galeria");
        TextView page=text((model.page+1)+" / "+pages,14,MUTED);page.setGravity(Gravity.CENTER);page.setContentDescription("Página "+(model.page+1)+" de "+pages);
        navigation.addView(previous,weighted()); navigation.addView(page,weighted()); navigation.addView(next,weighted());
        String[] kinds={"Todos","Imagens","Vídeos"};
        for(int i=0;i<3;i++){
            boolean active=model.kind.equals(kinds[i]);
            Button chip=kindButtons[i];
            chip.setSelected(active);
            chip.setBackground(ui.shape(active?ACCENT:CARD,26,active?0:ui.field,active?0:1));
            chip.setTextColor(active?ui.onAccent:TEXT);
        }
        int columns=wide?4:largeText?2:3;
        LinearLayout line=null;
        int start=model.page*PAGE_SIZE, end=Math.min(filtered.size(),start+PAGE_SIZE);
        for(int slot=start;slot<end;slot++){
            if((slot-start)%columns==0){line=row();galleryList.addView(line);}
            int index=filtered.get(slot);
            LinearLayout.LayoutParams tile=weighted();
            tile.setMargins(dp(3),dp(4),dp(3),dp(4));
            line.addView(mediaTile(index,generation),tile);
        }
        if(line!=null)while(line.getChildCount()<columns){
            LinearLayout.LayoutParams spacer=weighted();spacer.setMargins(dp(3),0,dp(3),0);
            line.addView(new Space(this),spacer);
        }
        if(pages>1)galleryList.addView(navigation);
        if(filtered.isEmpty()) galleryList.addView(text("Nenhum arquivo neste filtro.",14,MUTED));
        updateSelection();
    }
    private FrameLayout mediaTile(int index,int generation){
        JSONObject item=model.items.optJSONObject(index);
        String name=item.optString("name"),kind=item.optString("kind");
        boolean video=kind.equals("Vídeos"),image=kind.equals("Imagens");
        FrameLayout tile=new FrameLayout(this){
            @Override protected void onMeasure(int width,int height){
                super.onMeasure(width,MeasureSpec.makeMeasureSpec(MeasureSpec.getSize(width),MeasureSpec.EXACTLY));
            }
        };
        tile.setBackground(ui.shape(CARD,13,0,0));tile.setClipToOutline(true);
        ImageView preview=new ImageView(this);
        preview.setScaleType(ImageView.ScaleType.CENTER);
        preview.setImageDrawable(ui.icon(video?"play":image?"photo":"folder",MUTED));
        tile.addView(preview,new FrameLayout.LayoutParams(-1,-1));
        preview.setContentDescription((video?"Ver prévia de ":image?"Ver imagem inteira de ":"Abrir origem de ")+name);
        preview.setOnClickListener(v -> {
            if(video)previewVideo(index);
            else if(image)previewImage(index);
            else openUri(item.optString("origin"));
        });
        preview.setOnLongClickListener(v -> {message(name+" · "+item.optString("host"));return true;});

        if(!image){
            TextView badge=text(video?"Vídeo":name,14,Color.WHITE);
            if(video)preview.setTag(badge);
            badge.setTextSize(12);badge.setMaxLines(2);
            badge.setBackground(ui.shape(0xb5000000,9,0,0));
            badge.setPadding(dp(5),dp(2),dp(6),dp(2));
            if(video)badge.setCompoundDrawablesWithIntrinsicBounds(ui.icon("play",Color.WHITE),null,null,null);
            FrameLayout.LayoutParams label=new FrameLayout.LayoutParams(-2,-2,Gravity.BOTTOM|Gravity.START);
            label.setMargins(dp(6),0,dp(6),dp(6));tile.addView(badge,label);
        }
        if(video||image)loadThumbnail(index,preview,generation);
        CheckBox select=checkbox("",model.selected.contains(index));
        Ui.key(select,"selecionar_"+index);
        select.setEnabled(model.snapshot.optBoolean("catalog_complete",true));
        select.setContentDescription("Selecionar "+name);
        select.setButtonDrawable((android.graphics.drawable.Drawable)null);
        select.setBackground(null);
        select.setPadding(dp(14),dp(8),dp(8),dp(14));
        select.setGravity(Gravity.CENTER_VERTICAL);
        styleSelection(select);
        select.setOnCheckedChangeListener((b,checked) -> {
            if(checked)model.selected.add(index);else model.selected.remove(index);
            styleSelection(select);updateSelection();
        });
        tile.addView(select,new FrameLayout.LayoutParams(dp(48),dp(48),Gravity.TOP|Gravity.END));
        return tile;
    }

    private void styleSelection(CheckBox select){
        boolean checked=select.isChecked();
        GradientDrawable circle=ui.shape(checked?ACCENT:0x77000000,16,Color.WHITE,checked?0:2);
        circle.setSize(dp(26),dp(26));
        android.graphics.drawable.Drawable icon=circle;
        if(checked)icon=new android.graphics.drawable.LayerDrawable(new android.graphics.drawable.Drawable[]{circle,ui.icon("check",ui.onAccent)});
        select.setCompoundDrawablesWithIntrinsicBounds(icon,null,null,null);
    }

    private void showCover(ImageView view,Bitmap image,String key){
        view.setScaleType(ImageView.ScaleType.CENTER_CROP);
        view.setImageBitmap(image);
        Long seconds=model.durations.get(key);
        if(seconds!=null && view.getTag() instanceof TextView)
            ((TextView)view.getTag()).setText(String.format(Locale.ROOT,"%d:%02d",seconds/60,seconds%60));
    }

    private void loadThumbnail(int index,ImageView view,int generation) {
        int queue=model.snapshot.optInt("queue_id"); String key=queue+":"+index;
        Bitmap cached=model.thumbnails.get(key); if(cached!=null) { showCover(view,cached,key); return; }
        model.images.execute(() -> {
            if(destroyed || generation!=galleryGeneration || model.engine==null)return;
            try {
                PyObject result=model.engine.callAttr("thumbnail",queue,index);
                byte[] data=result==null ? null : result.toJava(byte[].class);
                Bitmap bitmap=data==null ? null : decodeImage(data,480,360);
                if(bitmap==null && model.items.optJSONObject(index).optString("kind").equals("Vídeos"))bitmap=PreviewMedia.cover(model,queue,index);
                if(bitmap==null)return; model.thumbnails.put(key,bitmap);
                final Bitmap ready=bitmap;
                handler.post(() -> { if(!destroyed && generation==galleryGeneration){showCover(view,ready,key);} });
            } catch(Exception ignored) { }
        });
    }

    private Bitmap decodeImage(byte[] data,int width,int height) {
        BitmapFactory.Options o=new BitmapFactory.Options();o.inJustDecodeBounds=true;BitmapFactory.decodeByteArray(data,0,data.length,o);
        if(o.outWidth<=0||o.outHeight<=0||(long)o.outWidth*o.outHeight>40_000_000)return null;
        o.inSampleSize=1;while(o.outWidth/o.inSampleSize>width||o.outHeight/o.inSampleSize>height)o.inSampleSize*=2;
        o.inJustDecodeBounds=false;return BitmapFactory.decodeByteArray(data,0,data.length,o);
    }

    private void previewImage(int index) {
        int queue=model.snapshot.optInt("queue_id");LinearLayout panel=card();ImageView image=new ImageView(this);image.setScaleType(ImageView.ScaleType.FIT_CENTER);
        image.setImageBitmap(model.thumbnails.get(queue+":"+index));panel.addView(image,new LinearLayout.LayoutParams(-1,dp(380)));
        TextView info=text("Carregando imagem inteira…",14,MUTED);panel.addView(info);
        ScrollView scroll=new ScrollView(this);scroll.addView(panel);
        AlertDialog dialog=new AlertDialog.Builder(this).setTitle("Imagem inteira").setView(scroll).setNegativeButton("Fechar",null).create();activeVideoDialog=dialog;
        final boolean[] closed={false};dialog.setOnDismissListener(d -> {closed[0]=true;image.setImageDrawable(null);});dialog.show();
        model.images.execute(() -> {try {
            PyObject result=model.engine.callAttr("thumbnail",queue,index,true);byte[] data=result==null?null:result.toJava(byte[].class);
            Bitmap bitmap=data==null?null:decodeImage(data,1600,1600);
            handler.post(() -> {if(!closed[0]&&!destroyed){if(bitmap!=null){image.setImageBitmap(bitmap);info.setText("Imagem inteira, sem cortes");}else info.setText("Imagem indisponível; download continua disponível.");}});
        }catch(Exception e){handler.post(() -> {if(!closed[0])info.setText("Prévia indisponível.");});}});
    }

    private void previewVideo(int index) {
        videoRendered=false;
        int queue=model.snapshot.optInt("queue_id");LinearLayout panel=card();
        FrameLayout box=new FrameLayout(this);panel.addView(box,new LinearLayout.LayoutParams(-1,dp(300)));
        ImageView cover=new ImageView(this);cover.setScaleType(ImageView.ScaleType.FIT_CENTER);cover.setImageBitmap(model.thumbnails.get(queue+":"+index));box.addView(cover,new FrameLayout.LayoutParams(-1,-1));
        android.view.SurfaceView video=new android.view.SurfaceView(this);box.addView(video,new FrameLayout.LayoutParams(-1,-1,Gravity.CENTER));
        TextView info=text("Carregando prévia sem áudio…",14,MUTED);panel.addView(info);
        final android.media.MediaPlayer[] player={null};final PreviewMedia[] source={null};final boolean[] closed={false},prepared={false};
        Button play=button("Pausar / reproduzir",false,() -> {if(player[0]!=null && prepared[0]){if(player[0].isPlaying())player[0].pause();else {if(player[0].getCurrentPosition()>=9900)player[0].seekTo(0);player[0].start();}}});play.setEnabled(false);play.setVisibility(View.GONE);panel.addView(play);
        ScrollView scroll=new ScrollView(this);scroll.addView(panel);
        AlertDialog dialog=new AlertDialog.Builder(this).setTitle("Prévia do vídeo · 10 segundos").setView(scroll).setNegativeButton("Voltar",null).create();activeVideoDialog=dialog;
        final Runnable[] timer={null};
        Runnable fallback=() -> {if(closed[0])return;prepared[0]=false;if(player[0]!=null){player[0].release();player[0]=null;}video.setVisibility(View.GONE);cover.setVisibility(View.VISIBLE);play.setEnabled(false);play.setVisibility(View.GONE);if(cover.getDrawable()==null)box.setVisibility(View.GONE);info.setText("Prévia indisponível. Você ainda pode tentar baixar o arquivo.");};
        timer[0]=() -> {if(closed[0]||!prepared[0]||player[0]==null)return;if(player[0].isPlaying()&&player[0].getCurrentPosition()>=10000){player[0].pause();info.setText("Prévia de 10 segundos concluída");}handler.postDelayed(timer[0],80);};
        dialog.setOnDismissListener(d -> {closed[0]=true;handler.removeCallbacks(timer[0]);if(player[0]!=null){player[0].release();player[0]=null;}if(source[0]!=null)model.images.execute(() -> source[0].close());});
        video.getHolder().addCallback(new android.view.SurfaceHolder.Callback(){
            public void surfaceChanged(android.view.SurfaceHolder h,int f,int w,int ht){}
            public void surfaceDestroyed(android.view.SurfaceHolder h){}
            public void surfaceCreated(android.view.SurfaceHolder h){
                model.images.execute(() -> {try {
                    PreviewMedia data=new PreviewMedia(model,queue,index,false);
                    handler.post(() -> {if(closed[0]){model.images.execute(data::close);return;}source[0]=data;
                        try {android.media.MediaPlayer mp=new android.media.MediaPlayer();player[0]=mp;mp.setDisplay(h);mp.setDataSource(data);mp.setVolume(0,0);
                            mp.setOnInfoListener((p,what,extra) -> {if(what==android.media.MediaPlayer.MEDIA_INFO_VIDEO_RENDERING_START)videoRendered=true;return false;});
                            mp.setOnErrorListener((p,w,e) -> {fallback.run();return true;});
                            mp.setOnPreparedListener(p -> {if(closed[0])return;int w=p.getVideoWidth(),ht=p.getVideoHeight();if(w<=0||ht<=0||(long)w*ht>8_294_400){fallback.run();return;}
                                float scale=Math.min((float)box.getWidth()/w,(float)box.getHeight()/ht);video.setLayoutParams(new FrameLayout.LayoutParams(Math.max(1,Math.round(w*scale)),Math.max(1,Math.round(ht*scale)),Gravity.CENTER));
                                prepared[0]=true;cover.setVisibility(View.GONE);play.setEnabled(true);play.setVisibility(View.VISIBLE);info.setText("Até 10 segundos • sem áudio • limite de 24 MiB");p.start();handler.post(timer[0]);});
                            mp.prepareAsync();
                        }catch(Exception e){fallback.run();}
                    });
                }catch(Exception e){handler.post(fallback);}});
            }
        });dialog.show();
        handler.postDelayed(() -> {if(!closed[0]&&!prepared[0])fallback.run();},25000);
    }

    private void offerRecovery() {
        JSONArray sessions=model.snapshot.optJSONArray("recoveries");if(sessions==null||sessions.length()==0){message("Nenhuma sessão interrompida.");return;}
        String[] titles=new String[sessions.length()];for(int i=0;i<titles.length;i++)titles[i]=sessions.optJSONObject(i).optString("title");
        activeRecoveryDialog=new AlertDialog.Builder(this).setTitle("Continuar de onde parou?").setItems(titles,(d,n) -> {
            startServiceAction(new Intent(this,DownloadService.class).setAction("recover").putExtra("id",sessions.optJSONObject(n).optString("id")));
            openGalleryWhenReady=true;
        }).setNegativeButton("Agora não",null).show();
    }

    private LinearLayout queueListing;
    private Button retryAll;
    private String queueState="", lastRows="";
    private boolean loadingRows;
    private final String[] states={"Todos","pending","downloading","completed","skipped","failed","cancelled"};
    private final String[] filters={"Todos","Pendentes","Baixando","Concluídos","Ignorados","Falhas","Interrompidos"};
    private final String[] statuses={"Todos","Pendente","Baixando","Concluído","Ignorado","Falha","Interrompido"};

    private void showQueue() {
        content.addView(ui.heading("Downloads e falhas",24));
        content.addView(button("Conferir páginas e arquivos",false,() -> showCoverage(0,0)));
        content.addView(button("Abrir arquivos",false,() -> showTab(2)));
        retryAll=button("Repetir todas as falhas",true,() ->
                startServiceAction(new Intent(this,DownloadService.class).setAction("retry").putExtra("indices","null")));
        retryAll.setVisibility(View.GONE);
        content.addView(retryAll);
        Spinner filter=new Spinner(this);
        ui.spinner(filter,filters);
        filter.setSelection(java.util.Arrays.asList(states).indexOf(queueFilter));
        content.addView(filter);
        filter.setOnItemSelectedListener(new AdapterView.OnItemSelectedListener(){
            public void onNothingSelected(AdapterView<?> p){}
            public void onItemSelected(AdapterView<?> p,View v,int n,long id){
                if(!queueFilter.equals(states[n])){queueFilter=states[n];queuePage=0;showTab(3);}
            }
        });
        content.addView(button("Atualizar fila",false,() -> showTab(3)));
        queueListing=column();
        content.addView(queueListing);
        loadingRows=false;
        queueState=lastRows="";
    }

    private void refreshQueue(JSONObject snapshot,boolean busy){
        if(queueListing==null || model.engine==null)return;
        if(busy)retryAll.setVisibility(View.GONE);
        if(loadingRows)return;
        String state=snapshot.optInt("queue_id")+"/"+snapshot.optString("state")+"/"+busy
                +"/"+snapshot.optInt("completed")+"/"+snapshot.optInt("failed")+"/"+snapshot.optInt("skipped");
        if(!busy && state.equals(queueState))return;
        LinearLayout target=queueListing;
        int offset=queuePage*50;
        String filter=queueFilter;
        loadingRows=true;
        // Read on the model executor without marking a download as pending.
        model.io.execute(() -> {
            try {
                String json=model.engine.callAttr("queue",offset,filter).toString();
                JSONObject data=new JSONObject(json);
                handler.post(() -> {
                    if(destroyed || target!=queueListing)return;
                    loadingRows=false;
                    if(!json.equals(lastRows) || !state.equals(queueState)){
                        drawQueue(data,busy);
                        lastRows=json;queueState=state;
                    }
                });
            }catch(Exception error){
                handler.post(() -> {
                    if(!destroyed && target==queueListing){
                        loadingRows=false;queueState=state;
                        message("Não foi possível ler a fila.");
                    }
                });
            }
        });
    }

    private void drawQueue(JSONObject data,boolean busy){
        int total=data.optInt("total");
        if(queuePage>0 && queuePage*50>=total){
            queuePage=Math.max(0,(total-1)/50);
            showTab(3);
            return;
        }
        retryAll.setVisibility(!busy && data.optBoolean("has_failures")?View.VISIBLE:View.GONE);
        LinearLayout listing=queueListing;
        listing.removeAllViews();
        listing.addView(text(quantity(total,"arquivo","arquivos")+" • página "+(queuePage+1),14,MUTED));
        JSONArray rows=data.optJSONArray("rows");
        for(int i=0;i<rows.length();i++){
            JSONObject r=rows.optJSONObject(i);
            LinearLayout c=card();
            c.addView(text(r.optString("name"),14,TEXT));
            int n=java.util.Arrays.asList(states).indexOf(r.optString("status"));
            String label=n<0?"Aguardando":statuses[n];
            if(n==2 && data.optBoolean("paused"))label="Fila pausada";
            TextView itemStatus=text(label+" · "+r.optInt("pct")+"%",14,MUTED);
            Ui.key(itemStatus,"estado_"+r.optInt("index"));
            c.addView(itemStatus);
            if(!r.optString("error").isEmpty())c.addView(text(r.optString("error"),13,ui.error));
            if(!busy && n==5)c.addView(button("Tentar novamente",false,() ->
                    startServiceAction(new Intent(this,DownloadService.class).setAction("retry")
                            .putExtra("indices","["+r.optInt("index")+"]"))));
            listing.addView(c);
        }
        if(queuePage>0)listing.addView(button("Página anterior",false,() -> {queuePage--;showTab(3);}));
        if((queuePage+1)*50<total)listing.addView(button("Próxima página",false,() -> {queuePage++;showTab(3);}));
    }

    private void showHistory() {
        content.addView(ui.heading("Histórico",24));LinearLayout list=column();content.addView(list);
        Button clear=button("Limpar histórico",false,() -> historyClearDialog=new AlertDialog.Builder(this)
            .setTitle("Limpar histórico?")
            .setMessage("Apagar a lista de atividades anteriores? Os arquivos baixados e as tarefas pendentes serão mantidos.")
            .setNegativeButton("Cancelar",null)
            .setPositiveButton("Limpar histórico",(dialog,which) -> model.call("clear_history",result -> {
                recentQueue=-1;recentState="";
                if(tab==4)showTab(4);
                message("Histórico limpo.");
            })).show());
        Ui.key(clear,"limpar_historico");clear.setEnabled(false);content.addView(clear);
        model.call("history_json",r -> {if(tab!=4||destroyed)return;try{JSONArray all=new JSONArray(r.toString());if(all.length()==0)list.addView(text("Nenhum download no histórico.",14,MUTED));
            clear.setEnabled(all.length()>0);
            for(int i=0;i<all.length();i++){JSONObject entry=all.getJSONObject(i);LinearLayout c=card();c.addView(text(entry.optString("title"),16,TEXT));c.addView(text(new java.text.SimpleDateFormat("dd/MM/yyyy HH:mm",Locale.getDefault()).format(new java.util.Date((long)(entry.optDouble("time")*1000)))+" · "+entry.optInt("elapsed")+"s",13,MUTED));c.addView(text(totals(entry),14,TEXT));list.addView(c);}
        }catch(Exception e){message("Histórico indisponível.");}});
    }

    private void showDiagnostics() {
        content.addView(ui.heading("Diagnóstico",24));
        content.addView(text("Capas: até 8 MiB em memória. A imagem ampliada e o vídeo são liberados ao fechar a prévia. Downloads, cookies, histórico e retomada ficam salvos.",15,MUTED));
        content.addView(button("Limpar cache de capas",false,() -> {model.thumbnails.evictAll();message("Cache de capas limpo.");}));
        content.addView(button("Ver falhas e atividade",false,this::showLogs));
        content.addView(button("Compartilhar diagnóstico",true,() -> model.call("report",r -> {Intent send=new Intent(Intent.ACTION_SEND).setType("text/plain").putExtra(Intent.EXTRA_TEXT,r.toString());startActivity(Intent.createChooser(send,"Diagnóstico sem cookies nem links"));})));
    }

    private void showFiles() {
        content.addView(ui.heading("Seus arquivos",26));
        boolean externalDestination=!model.snapshot.optString("destination").isEmpty();
        content.addView(text(externalDestination ? "Arquivos salvos automaticamente na pasta escolhida. Para ver downloads anteriores, selecione a pasta usada em Baixar."
                : "Na pasta do aplicativo. Exportar cria uma cópia fora do BUIDL.",12,MUTED));
        if(externalDestination)content.addView(button("Abrir pasta escolhida",true,() -> {
            try { Uri tree=Uri.parse(model.snapshot.optString("destination"));
                Uri folder=DocumentsContract.buildDocumentUriUsingTree(tree,DocumentsContract.getTreeDocumentId(tree));
                startActivity(new Intent(Intent.ACTION_VIEW).setDataAndType(folder,DocumentsContract.Document.MIME_TYPE_DIR).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION));
            }catch(Exception e){message("Abra a pasta escolhida pelo gerenciador de arquivos do Android.");}
        }));
        else content.addView(button("Exportar arquivos para uma pasta",true,() -> {
            if(model.snapshot.optBoolean("busy")) { message("Aguarde o download terminar para exportar."); return; }
            startActivityForResult(new Intent(Intent.ACTION_OPEN_DOCUMENT_TREE).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION|Intent.FLAG_GRANT_WRITE_URI_PERMISSION|Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION),PICK_EXPORT);
        }));
        content.addView(button("Atualizar lista",false,() -> showTab(2)));
        final LinearLayout listing=column(); content.addView(listing); listing.addView(text("Lendo arquivos…",12,MUTED));
        model.call("files",result -> {
            if(destroyed||tab!=2)return; listing.removeAllViews();
            try { JSONArray files=new JSONArray(result.toString());
                if(files.length()==0){LinearLayout empty=card();section(empty,"Tudo o que você guardar, aqui","folder");empty.addView(text("Ainda não há downloads nesta pasta. Escolha uma thread para começar.",15,MUTED));empty.addView(button("Escolher um tópico",true,() -> showTab(0)));listing.addView(empty);return;}
                listing.addView(text(quantity(files.length(),"arquivo","arquivos")+" • "+(externalDestination ? model.snapshot.optString("destination_label") : model.downloads),11,MUTED));
                int limit=Math.min(files.length(),150);
                for(int i=0;i<limit;i++){ JSONObject f=files.getJSONObject(i); LinearLayout c=card(); c.addView(text(f.getString("name"),14,TEXT));
                    c.addView(text(f.optString("relative")+"\n"+android.text.format.Formatter.formatFileSize(this,f.optLong("size")),10,MUTED));
                    Button open=button("Abrir / visualizar",false,() -> openFile(f));open.setContentDescription("Abrir arquivo "+f.optString("name"));c.addView(open);listing.addView(c); }
                if(files.length()>limit)listing.addView(text("Mostrando os primeiros 150. Os demais continuam na pasta de destino.",12,MUTED));
            }catch(Exception e){message(e.getMessage());}
        });
    }
    private void openFile(JSONObject file) {
        try { Uri uri=file.has("uri") ? Uri.parse(file.getString("uri")) : FileProvider.getUriForFile(this,getPackageName()+".files",new File(file.getString("path")));
            if(!"content".equals(uri.getScheme()))throw new IllegalArgumentException("URI inválida");
            startActivity(new Intent(Intent.ACTION_VIEW).setDataAndType(uri,file.getString("mime")).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION));
        }catch(Exception e){message("Não há um aplicativo compatível para abrir este arquivo. Você pode exportá-lo.");}
    }
    private void openUri(String url) { Uri uri=Uri.parse(url); if(!"https".equals(uri.getScheme())&&!"http".equals(uri.getScheme()))return;
        try{startActivity(new Intent(Intent.ACTION_VIEW,uri));}catch(Exception e){message("Não há navegador disponível.");} }
    private AlertDialog coverageDialog;
    private void showCoverage(int page,int offset) {
        model.call("coverage_report",result -> {
            if(destroyed)return;
            try {
                JSONObject data=new JSONObject(result.toString());
                if(coverageDialog!=null)coverageDialog.dismiss();
                LinearLayout panel=column();panel.setPadding(dp(16),0,dp(16),0);
                TextView summary=text(data.optString("summary"),13,TEXT);summary.setTextIsSelectable(true);panel.addView(summary);
                JSONArray pages=data.optJSONArray("pages");
                if(pages!=null && pages.length()>0){
                    String[] names=new String[pages.length()];
                    for(int i=0;i<pages.length();i++){
                        JSONObject p=pages.optJSONObject(i);int n=p.optInt("number");
                        names[i]=(n==0?"Catálogo recuperado":"Página "+n)+" · "+p.optInt("posts")+" publicações";
                    }
                    Button choose=button(page==0?"Escolher página da thread":"Página "+page+" · trocar",false,() ->
                        new AlertDialog.Builder(this).setTitle("Página da thread").setItems(names,(d,n) -> showCoverage(pages.optJSONObject(n).optInt("number"),0)).setNegativeButton("Voltar",null).show());
                    panel.addView(choose);
                    if(page==0 && pages.optJSONObject(0).optInt("number")!=0){showCoverage(pages.optJSONObject(0).optInt("number"),0);return;}
                }
                panel.addView(button("Copiar página completa",false,() -> model.call("coverage_text",copied -> {
                    if(destroyed)return;
                    try {
                        android.content.ClipboardManager clipboard=getSystemService(android.content.ClipboardManager.class);
                        clipboard.setPrimaryClip(android.content.ClipData.newPlainText("Conferência da thread",copied.toString()));
                        android.widget.Toast.makeText(this,"Página copiada.",android.widget.Toast.LENGTH_SHORT).show();
                    }catch(Exception e){message("Não foi possível copiar. Selecione o trecho desejado para copiar.");}
                },page)));
                TextView details=text(data.optString("text","Nenhuma página registrada ainda."),12,TEXT);details.setTextIsSelectable(true);panel.addView(details);
                if(offset>0)panel.addView(button("Detalhes anteriores",false,() -> showCoverage(page,Math.max(0,offset-200))));
                if(data.optBoolean("more"))panel.addView(button("Mais detalhes",false,() -> showCoverage(page,offset+200)));
                ScrollView scroll=new ScrollView(this);scroll.addView(panel);
                coverageDialog=new AlertDialog.Builder(this).setTitle("Conferência da thread").setView(scroll)
                    .setNeutralButton("Atualizar",(d,w) -> showCoverage(page,offset)).setPositiveButton("Fechar",null).create();
                coverageDialog.show();
            }catch(Exception e){message("Não foi possível ler a conferência.");}
        },page,offset);
    }

    private void showLogs() {
        JSONObject s=model.snapshot; StringBuilder details=new StringBuilder(); JSONArray errors=s.optJSONArray("errors"), logs=s.optJSONArray("logs");
        if(errors!=null && errors.length()>0){details.append("FALHAS / AVISOS\n\n");for(int i=0;i<errors.length();i++)details.append(errors.optString(i)).append("\n\n");}
        details.append("ATIVIDADE\n\n"); if(logs!=null)for(int i=0;i<logs.length();i++)details.append(logs.optString(i)).append("\n\n");
        TextView text=text(details.toString(),12,TEXT); text.setTextIsSelectable(true); ScrollView scroll=new ScrollView(this); scroll.setPadding(dp(16),0,dp(16),0);scroll.addView(text);
        new AlertDialog.Builder(this).setTitle("Atividade do BUIDL").setView(scroll).setPositiveButton("Fechar",null).show();
    }
    private void message(String text) { if(!destroyed) new AlertDialog.Builder(this).setMessage(text).setPositiveButton("OK",null).show(); }

    @Override protected void onActivityResult(int request,int result,Intent data) {
        super.onActivityResult(request,result,data);
        if(request==CAPTURE_COOKIES) {
            if(result==RESULT_OK) message("Cookies salvos e prontos para uso. Se o site pedir login novamente, repita a captura.");
            return;
        }
        if(result!=RESULT_OK||data==null||data.getData()==null)return;
        Uri uri=data.getData();
        if(request==PICK_DESTINATION) {
            if(model.pending || model.snapshot.optBoolean("busy")) { message("Aguarde a operação terminar e escolha a pasta novamente."); return; }
            try {
                int grants=data.getFlags()&(Intent.FLAG_GRANT_READ_URI_PERMISSION|Intent.FLAG_GRANT_WRITE_URI_PERMISSION);
                if(grants!=(Intent.FLAG_GRANT_READ_URI_PERMISSION|Intent.FLAG_GRANT_WRITE_URI_PERMISSION))throw new SecurityException();
                getContentResolver().takePersistableUriPermission(uri,grants);
                model.call("set_destination",unused -> {updateStatus();message("Pasta escolhida. Os próximos downloads serão salvos nela automaticamente.");},uri.toString());
            }catch(Exception e){message("Não foi possível obter permissão de escrita. Escolha outra pasta ou crie uma subpasta em Documentos/Downloads.");}
        } else if(request==PICK_COOKIES) {
            model.io.execute(() -> { File pending=new File(getFilesDir(),"cookies.pending");
                try(InputStream input=getContentResolver().openInputStream(uri); FileOutputStream output=new FileOutputStream(pending)) {
                    if(input==null)throw new IllegalArgumentException("Arquivo indisponível");
                    byte[] buffer=new byte[8192]; int size,total=0;
                    while((size=input.read(buffer))!=-1) { total+=size; if(total>2*1024*1024)throw new IllegalArgumentException("Cookies maiores que 2 MiB."); output.write(buffer,0,size); }
                    output.flush(); model.call("import_cookies",unused -> message("Cookies importados."),pending.getAbsolutePath());
                }catch(Exception e){model.error(e);pending.delete();}
            });
        } else if(request==PICK_EXPORT) {
            getContentResolver().takePersistableUriPermission(uri,data.getFlags()&(Intent.FLAG_GRANT_READ_URI_PERMISSION|Intent.FLAG_GRANT_WRITE_URI_PERMISSION));
            TextView progress=text("Preparando exportação…",14,TEXT); progress.setPadding(dp(20),dp(20),dp(20),dp(20));
            AlertDialog dialog=new AlertDialog.Builder(this).setTitle("Exportar arquivos").setView(progress).setCancelable(false).create();dialog.show();
            model.io.execute(() -> { String outcome;
                try { JSONArray files=new JSONArray(model.engine.callAttr("files").toString());
                    int copied=ExportFiles.copy(this,model.downloads,uri,files,(done,total) -> handler.post(() -> progress.setText(done+" / "+quantity(total,"arquivo exportado","arquivos exportados"))));
                    outcome=copied==1?"1 arquivo exportado. O original foi mantido no BUIDL.":copied+" arquivos exportados. Os originais foram mantidos no BUIDL.";
                }catch(Exception e){outcome="Não foi possível concluir a exportação: "+e.getMessage();}
                final String message=outcome;handler.post(() -> { if(!destroyed){dialog.dismiss();message(message);} });
            });
        }
    }
}
