package com.sujirobase.buidl;

import android.app.AlertDialog;
import android.content.Context;
import android.content.Intent;
import android.graphics.Bitmap;
import android.view.View;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.CheckBox;
import android.widget.EditText;
import android.widget.TextView;
import androidx.test.core.app.ActivityScenario;
import androidx.test.core.app.ApplicationProvider;
import androidx.test.ext.junit.runners.AndroidJUnit4;
import androidx.test.platform.app.InstrumentationRegistry;
import org.json.JSONArray;
import org.junit.Test;
import org.junit.runner.RunWith;
import java.io.File;
import java.io.FileOutputStream;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.util.concurrent.atomic.AtomicReference;
import java.util.function.BooleanSupplier;
import static org.junit.Assert.*;

@RunWith(AndroidJUnit4.class)
public class SmokeTest {
    @Test public void cleanupFixtures() throws Exception {
        BuidlApplication context=ApplicationProvider.getApplicationContext();AppModel model=context.model;
        until(() -> model.engine!=null);assertFalse(model.snapshot.optBoolean("busy"));
        String title=InstrumentationRegistry.getArguments().getString("fixture_title","");
        assertTrue("Only a named synthetic fixture may be removed",title.matches("BUIDL Android QA [0-9]{6}"));
        File folder=new File(model.downloads,title);
        if(folder.exists()) {
            String base=folder.getCanonicalPath();assertTrue(base.startsWith(model.downloads.getCanonicalPath()+File.separator));
            java.util.Set<String> allowed=new java.util.HashSet<>(java.util.Arrays.asList("photo1.jpg","photo2.jpg","photo3.jpg","video.mp4","pack.zip",".fpd_state.json"));
            java.util.List<File> found=new java.util.ArrayList<>();collectFixture(folder,base,allowed,found);
            for(File file:found)assertTrue("Delete synthetic file: "+file,file.delete());
        }
        android.content.SharedPreferences prefs=context.getSharedPreferences("buidl",Context.MODE_PRIVATE);
        if(prefs.getString("url","").equals("http://127.0.0.1:8876/threads/qa"))prefs.edit().putString("url","").commit();
        assertFalse("Synthetic cookies must be removed through the UI",new File(context.getFilesDir(),"cookies.txt").exists());
        System.out.println("BUIDL QA: synthetic downloads removed; user folders untouched");
    }
    private static void collectFixture(File folder,String base,java.util.Set<String> allowed,java.util.List<File> found) throws Exception {
        File[] children=folder.listFiles();assertNotNull(children);
        for(File child:children){assertTrue(child.getCanonicalPath().startsWith(base+File.separator));
            if(child.isDirectory()){assertTrue(child.getName().equals("Photos")||child.getName().equals("Videos"));collectFixture(child,base,allowed,found);}
            else {assertTrue("Unexpected file: "+child,allowed.contains(child.getName()));assertTrue(child.length()<2*1024*1024);found.add(child);}
        }found.add(folder);
    }
    private static void until(BooleanSupplier condition) throws Exception {
        long end=System.currentTimeMillis()+45000;
        while(!condition.getAsBoolean()&&System.currentTimeMillis()<end)Thread.sleep(100);
        assertTrue("Timed out waiting for app state",condition.getAsBoolean());
    }
    private static View find(View root,String label) {
        if(Ui.hasKey(root,label))return root;
        if(label.contentEquals(root.getContentDescription()==null?"":root.getContentDescription()))return root;
        if(root instanceof TextView && label.contentEquals(((TextView)root).getText()))return root;
        if(root instanceof ViewGroup)for(int i=0;i<((ViewGroup)root).getChildCount();i++){View result=find(((ViewGroup)root).getChildAt(i),label);if(result!=null)return result;}
        return null;
    }
    private static void click(MainActivity activity,String label) {
        View view=find(activity.getWindow().getDecorView(),label);assertNotNull(label,view);assertTrue(label+" disabled",view.isEnabled());view.performClick();
    }
    private static AlertDialog videoDialog(MainActivity activity) throws Exception {
        Field field=MainActivity.class.getDeclaredField("activeVideoDialog");field.setAccessible(true);return (AlertDialog)field.get(activity);
    }
    private static void screenshot(Context context,String name) throws Exception {
        Bitmap bitmap=InstrumentationRegistry.getInstrumentation().getUiAutomation().takeScreenshot();
        assertNotNull(bitmap);try(FileOutputStream out=new FileOutputStream(new File(context.getFilesDir(),name))){bitmap.compress(Bitmap.CompressFormat.PNG,100,out);}bitmap.recycle();
    }

    @Test public void fullWorkflow() throws Exception {
        BuidlApplication context=ApplicationProvider.getApplicationContext();AppModel model=context.model;
        if(android.os.Build.VERSION.SDK_INT>=33 && context.getPackageName().endsWith(".qa")) {
            InstrumentationRegistry.getInstrumentation().getUiAutomation().grantRuntimePermission(
                    context.getPackageName(),android.Manifest.permission.POST_NOTIFICATIONS);
        }
        until(() -> model.engine!=null);
        assertFalse("Do not use personal cookies in smoke tests",model.snapshot.optBoolean("cookies"));
        try(ActivityScenario<MainActivity> scenario=ActivityScenario.launch(MainActivity.class)) {
            scenario.onActivity(a -> { EditText url=(EditText)find(a.getWindow().getDecorView(),"url_thread");assertNotNull(url);url.setText("http://127.0.0.1:8876/threads/qa");click(a,"analisar_thread"); });
            until(() -> model.snapshot.optString("state").equals("ready")&&!model.snapshot.optBoolean("busy"));
            assertEquals(6,model.items.length());int scans=model.snapshot.optInt("scan_count");
            until(() -> model.thumbnails.get(model.snapshot.optInt("queue_id")+":2")!=null);
            assertNotNull("Video without a supplied thumbnail gets a real cover before playback",model.thumbnails.get(model.snapshot.optInt("queue_id")+":2"));
            scenario.onActivity(a -> {try{Method method=MainActivity.class.getDeclaredMethod("previewImage",int.class);method.setAccessible(true);method.invoke(a,0);}catch(Exception e){throw new RuntimeException(e);}});
            AtomicReference<Boolean> imageReady=new AtomicReference<>(false);
            until(() -> {scenario.onActivity(a -> {try{imageReady.set(find(videoDialog(a).getWindow().getDecorView(),"Imagem inteira, sem cortes")!=null);}catch(Exception e){throw new RuntimeException(e);}});return imageReady.get();});
            Thread.sleep(500);screenshot(context,"qa-image.png");scenario.onActivity(a -> {try{videoDialog(a).dismiss();}catch(Exception e){throw new RuntimeException(e);}});
            scenario.onActivity(a -> {click(a,"Início");click(a,"Galeria");CheckBox select=(CheckBox)find(a.getWindow().getDecorView(),"selecionar_1");assertNotNull(select);select.setChecked(true);click(a,"Início");click(a,"Galeria");assertTrue(model.selected.contains(1));});
            assertEquals(scans,model.snapshot.optInt("scan_count"));
            scenario.recreate();
            scenario.onActivity(a -> {assertTrue("selection survived recreation",model.selected.contains(1));click(a,"baixar_selecionados");});
            until(() -> model.snapshot.optString("state").equals("done")&&!model.snapshot.optBoolean("busy"));
            assertEquals(1,model.snapshot.optInt("completed"));assertEquals(0,model.snapshot.optInt("failed"));
            AtomicReference<JSONArray> files=new AtomicReference<>();model.call("files",r -> {try{files.set(new JSONArray(r.toString()));}catch(Exception e){throw new RuntimeException(e);}});
            until(() -> files.get()!=null);assertEquals(1,files.get().length());assertEquals("photo2.jpg",files.get().getJSONObject(0).getString("name"));
            scenario.onActivity(a -> {click(a,"Início");click(a,"Galeria");click(a,"baixar_selecionados");});
            until(() -> model.snapshot.optInt("skipped")==1&&!model.snapshot.optBoolean("busy"));
            assertEquals(scans,model.snapshot.optInt("scan_count"));
            System.out.println("BUIDL QA: two pages, selective download, reuse and resume PASS");
            screenshot(context,"qa-gallery.png");

            // Exercise the actual Android MediaPlayer, then a host serving HTML.
            for(int index:new int[]{2,3}) {
                scenario.onActivity(a -> {try{Method method=MainActivity.class.getDeclaredMethod("previewVideo",int.class);method.setAccessible(true);method.invoke(a,index);}catch(Exception e){throw new RuntimeException(e);}});
                AtomicReference<Boolean> ready=new AtomicReference<>(false);
                until(() -> {scenario.onActivity(a -> {try{AlertDialog d=videoDialog(a);View play=find(d.getWindow().getDecorView(),"Pausar / reproduzir");
                    ready.set(index==2 ? play!=null&&play.isEnabled() : find(d.getWindow().getDecorView(),"Prévia indisponível. Você ainda pode tentar baixar o arquivo.")!=null && (play==null || !play.isShown()));
                }catch(Exception e){throw new RuntimeException(e);}});return ready.get();});
                if(index==2){AtomicReference<Boolean> rendered=new AtomicReference<>(false);until(() -> {scenario.onActivity(a -> {try{Field f=MainActivity.class.getDeclaredField("videoRendered");f.setAccessible(true);rendered.set(f.getBoolean(a));}catch(Exception e){throw new RuntimeException(e);}});return rendered.get();});}
                Thread.sleep(500);screenshot(context,index==2?"qa-video.png":"qa-video-fallback.png");
                if(index==2){ready.set(false);until(() -> {scenario.onActivity(a -> {try{ready.set(find(videoDialog(a).getWindow().getDecorView(),"Prévia de 10 segundos concluída")!=null);}catch(Exception e){throw new RuntimeException(e);}});return ready.get();});}
                scenario.onActivity(a -> {try{videoDialog(a).dismiss();}catch(Exception e){throw new RuntimeException(e);}});
                assertEquals(0,model.snapshot.optInt("failed"));
            }
            System.out.println("BUIDL QA: native video and cover fallback PASS");

            int queue=model.snapshot.optInt("queue_id");
            context.startForegroundService(new Intent(context,DownloadService.class).setAction("download").putExtra("queue",queue).putExtra("indices","null"));
            until(() -> model.snapshot.optString("state").equals("failed")&&!model.snapshot.optBoolean("busy"));
            assertEquals(4,model.snapshot.optInt("completed"));assertEquals(1,model.snapshot.optInt("skipped"));assertEquals(1,model.snapshot.optInt("failed"));
            assertTrue(model.snapshot.getJSONArray("errors").length()>0);
            screenshot(context,"qa-failures.png");
            files.set(null);model.call("files",r -> {try{files.set(new JSONArray(r.toString()));}catch(Exception e){throw new RuntimeException(e);}});
            until(() -> files.get()!=null);assertEquals(5,files.get().length());
            System.out.println("BUIDL QA: download all, honest failure count, saved files PASS");
            JSONArray rows=new org.json.JSONObject(model.engine.callAttr("queue",0,"failed").toString()).getJSONArray("rows");
            assertEquals(1,rows.length());assertEquals(3,rows.getJSONObject(0).getInt("index"));
            assertTrue(new JSONArray(model.engine.callAttr("history_json").toString()).length()>=3);
            String report=model.engine.callAttr("report").toString();assertFalse(report.contains("127.0.0.1"));assertFalse(report.contains("cookies.txt"));
            assertEquals("probe::en-US::TOKEN::1::abcdef12",new SaltRuntime().evaluate("function generateWT(t){return _sha256(navigator.userAgent+'::'+navigator.language+'::'+t+'::1::abcdef12');}"));
            try{new SaltRuntime().evaluate("while(true){}");fail("Unbounded JS should timeout");}catch(IllegalStateException expected){}
            System.out.println("BUIDL QA: covers, internal image, per-file queue, history, report and bounded JS PASS");
        }
    }

    private static void recordScreen(Context context, String name) throws Exception {
        InstrumentationRegistry.getInstrumentation().waitForIdleSync();
        Thread.sleep(650);
        screenshot(context, "qa-" + name + ".png");
    }

    private static BuidlApplication localApp() throws Exception {
        BuidlApplication app=ApplicationProvider.getApplicationContext();
        assertEquals("com.sujirobase.buidl.qa",app.getPackageName());
        until(() -> app.model.engine!=null && app.model.snapshot.has("state"));
        assertFalse(app.model.snapshot.optBoolean("cookies"));
        if(android.os.Build.VERSION.SDK_INT>=33)
            InstrumentationRegistry.getInstrumentation().getUiAutomation()
                .grantRuntimePermission(app.getPackageName(),android.Manifest.permission.POST_NOTIFICATIONS);
        return app;
    }

    @Test public void controlsDuringTransfer() throws Exception {
        BuidlApplication app=localApp();
        AppModel model=app.model;
        try(ActivityScenario<MainActivity> screen=ActivityScenario.launch(MainActivity.class)){
            screen.onActivity(a -> {
                ((EditText)find(a.getWindow().getDecorView(),"url_thread")).setText("http://127.0.0.1:8876/threads/resume");
                click(a,"Baixar tudo");
            });
            until(() -> model.snapshot.optLong("transferred")>0 && model.snapshot.optBoolean("busy"));
            screen.onActivity(a -> click(a,"Início"));
            recordScreen(app,"active");
            screen.onActivity(a -> click(a,"pausa_rapida"));
            until(() -> "paused".equals(model.snapshot.optString("state")));
            recordScreen(app,"paused");
            screen.onActivity(a -> click(a,"Fila"));
            recordScreen(app,"queue-paused");
            screen.onActivity(a -> click(a,"Continuar fila"));
            until(() -> "downloading".equals(model.snapshot.optString("state")));
            screen.onActivity(a -> click(a,"Parar fila"));
            until(() -> !model.snapshot.optBoolean("busy"));
            assertEquals("cancelled",model.snapshot.optString("state"));
            recordScreen(app,"stopped");
            screen.onActivity(a -> {
                View root=a.getWindow().getDecorView();
                TextView status=(TextView)find(root,"estado_0");
                assertTrue(status.getText().toString(),status.getText().toString().startsWith("Interrompido"));
                assertFalse(find(root,"Repetir todas as falhas").isShown());
            });
            screen.onActivity(a -> click(a,"Atualizar fila"));
            recordScreen(app,"queue-refreshed");
        }
    }

    @Test public void navigateAndFilter() throws Exception {
        BuidlApplication app=localApp();
        AppModel model=app.model;
        try(ActivityScenario<MainActivity> screen=ActivityScenario.launch(MainActivity.class)){
            screen.onActivity(a -> click(a,"Histórico"));
            recordScreen(app,"history-empty");
            screen.onActivity(a -> click(a,"Galeria"));
            recordScreen(app,"gallery-empty");
            screen.onActivity(a -> {
                click(a,"Início");
                click(a,"opcoes_avancadas");
                View root=a.getWindow().getDecorView();
                ((EditText)find(root,"connections")).setText("1");
                ((EditText)find(root,"delay")).setText("0");
            });
            recordScreen(app,"advanced");
            screen.onActivity(a -> {
                click(a,"Fila");
                click(a,"Início");
                View root=a.getWindow().getDecorView();
                assertEquals("1",((EditText)find(root,"connections")).getText().toString());
                click(a,"opcoes_avancadas");
                ((EditText)find(root,"url_thread")).setText("http://127.0.0.1:8876/threads/qa");
                click(a,"analisar_thread");
            });
            until(() -> "ready".equals(model.snapshot.optString("state")) && model.items.length()==6);
            screen.onActivity(a -> {
                click(a,"Galeria");
                click(a,"busca_filtros");
                View root=a.getWindow().getDecorView();
                EditText search=(EditText)find(root,"busca_galeria");
                search.setText("PHOTO2");
                assertNull(find(root,"selecionar_0"));
                click(a,"selecionar_1");
                search.setText("inexistente");
                assertNotNull(find(root,"Nenhum arquivo neste filtro."));
                assertTrue(model.selected.contains(1));
                assertTrue(((TextView)find(root,"contagem_galeria")).getText().toString().contains("fora do filtro"));
            });
            recordScreen(app,"search");
            screen.onActivity(a -> {
                ((EditText)find(a.getWindow().getDecorView(),"busca_galeria")).setText("");
                click(a,"busca_filtros");
                click(a,"baixar_selecionados");
            });
            until(() -> "done".equals(model.snapshot.optString("state")) && !model.snapshot.optBoolean("busy"));
            assertEquals(1,model.snapshot.optInt("completed"));
            for(String[] step:new String[][]{{"Fila","queue"},{"Abrir arquivos","files"},{"Histórico","history"},{"Início","recent"}}){
                screen.onActivity(a -> click(a,step[0]));
                recordScreen(app,step[1]);
            }
            screen.onActivity(a -> {
                assertNotNull(find(a.getWindow().getDecorView(),model.snapshot.optString("title")));
                click(a,"aparencia");
            });
            recordScreen(app,"settings");
        }
    }

    private static int historyCount(AppModel model){
        try{return new JSONArray(model.engine.callAttr("history_json").toString()).length();}
        catch(Exception e){throw new AssertionError(e);}
    }

    @Test public void retryOnlyFailed() throws Exception {
        BuidlApplication app=localApp();
        AppModel model=app.model;
        try(ActivityScenario<MainActivity> screen=ActivityScenario.launch(MainActivity.class)){
            screen.onActivity(a -> {
                ((EditText)find(a.getWindow().getDecorView(),"url_thread")).setText("http://127.0.0.1:8876/threads/qa");
                click(a,"Baixar tudo");
            });
            until(() -> !model.snapshot.optBoolean("busy") && model.snapshot.optInt("failed")==1);
            assertEquals(5,model.snapshot.optInt("completed"));
            screen.onActivity(a -> click(a,"Fila"));
            recordScreen(app,"failed-queue");
            for(String action:new String[]{"Tentar novamente","Repetir todas as falhas"}){
                int before=new JSONArray(model.engine.callAttr("history_json").toString()).length();
                screen.onActivity(a -> click(a,action));
                until(() -> !model.snapshot.optBoolean("busy") &&
                    historyCount(model)>before);
                assertEquals(1,model.snapshot.optInt("failed"));
                assertEquals(1,model.snapshot.optInt("total"));
                assertEquals(0,model.snapshot.optInt("completed"));
            }
            screen.onActivity(a -> click(a,"Ver falhas e atividade"));
            recordScreen(app,"logs");
        }
    }
}
