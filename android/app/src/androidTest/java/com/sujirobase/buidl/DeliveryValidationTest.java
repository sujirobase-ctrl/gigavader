package com.sujirobase.buidl;

import android.app.AlertDialog;
import android.view.View;
import android.view.ViewGroup;
import android.widget.TextView;
import androidx.test.core.app.ActivityScenario;
import androidx.test.core.app.ApplicationProvider;
import androidx.test.ext.junit.runners.AndroidJUnit4;
import androidx.test.platform.app.InstrumentationRegistry;
import com.chaquo.python.Python;
import com.chaquo.python.PyObject;
import java.io.*;
import java.lang.reflect.Field;
import java.nio.charset.StandardCharsets;
import org.json.JSONObject;
import org.junit.Test;
import org.junit.runner.RunWith;
import static org.junit.Assert.*;

@RunWith(AndroidJUnit4.class)
public class DeliveryValidationTest {
    private BuidlApplication app() throws Exception {
        BuidlApplication app=ApplicationProvider.getApplicationContext();
        assertTrue("Use QA package or a dedicated test user",app.getPackageName().equals("com.sujirobase.buidl.qa") || android.os.Process.myUid()>=1000000);
        long end=System.currentTimeMillis()+30000;
        while(app.model.engine==null && System.currentTimeMillis()<end)Thread.sleep(100);
        assertNotNull(app.model.engine);assertFalse(app.model.snapshot.optBoolean("busy"));
        return app;
    }
    private View find(View v,String key){
        if(Ui.hasKey(v,key) || v instanceof TextView && key.contentEquals(((TextView)v).getText()))return v;
        if(v instanceof ViewGroup)for(int i=0;i<((ViewGroup)v).getChildCount();i++){
            View child=find(((ViewGroup)v).getChildAt(i),key);if(child!=null)return child;
        }
        return null;
    }
    @Test public void twelvePagesAndAllFiles() throws Exception {
        assertTrue("HTTP benchmark uses a dedicated Android user",android.os.Process.myUid()>=1000000);
        BuidlApplication app=app();String source;
        try(InputStream in=InstrumentationRegistry.getInstrumentation().getContext().getAssets().open("mobile_eta_probe.py");ByteArrayOutputStream out=new ByteArrayOutputStream()){
            byte[] b=new byte[8192];int n;while((n=in.read(b))!=-1)out.write(b,0,n);source=out.toString("UTF-8");
        }
        PyObject globals=Python.getInstance().getModule("builtins").callAttr("dict");
        Python.getInstance().getModule("builtins").callAttr("exec",source,globals);
        String raw=globals.callAttr("__getitem__","run").call(app.model.engine,"http://127.0.0.1:8878").toString();
        try(FileOutputStream out=new FileOutputStream(new File(app.getFilesDir(),"eta-completeness.json"))){out.write(raw.getBytes(StandardCharsets.UTF_8));}
        JSONObject report=new JSONObject(raw);assertTrue(report.optString("error"),report.optBoolean("passed"));
        assertEquals(4,report.getJSONArray("cases").length());
    }
    @Test public void clearHistoryRequiresConfirmationAndPreservesFiles() throws Exception {
        BuidlApplication app=app();PyObject builtins=Python.getInstance().getModule("builtins");
        PyObject globals=builtins.callAttr("dict");globals.callAttr("__setitem__","engine",app.model.engine);
        builtins.callAttr("exec","import json,hashlib\nfrom src.downloaders import ThreadOptions\nfrom destination_storage import atomic_json\n"+
            "engine.history=[dict(title='Histórico de teste',time=1,elapsed=1,completed=1,skipped=0,failed=0,state='done')]\n"+
            "atomic_json(engine.history_path,engine.history)\n"+
            "(engine.download_dir/'preserve-test.txt').write_text('Keep downloaded file')\n"+
            "engine.recovery.begin('https://example.invalid/preserve-task',None,ThreadOptions(download_path=str(engine.download_dir)),True)\n"+
            "engine.recoveries=engine.recovery.pending()\n"+
            "def file_hashes():\n return {str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in engine.download_dir.rglob('*') if p.is_file()}\n"+
            "before=file_hashes()\npending=engine.recovery.path.read_bytes()\n",globals);
        Field field=MainActivity.class.getDeclaredField("historyClearDialog");field.setAccessible(true);
        try(ActivityScenario<MainActivity> screen=ActivityScenario.launch(MainActivity.class)){
            screen.onActivity(a -> find(a.getWindow().getDecorView(),"Histórico").performClick());Thread.sleep(900);
            screen.onActivity(a -> {
                try{
                    View clear=find(a.getWindow().getDecorView(),"limpar_historico");assertNotNull(clear);assertTrue(clear.isEnabled());clear.performClick();
                    AlertDialog dialog=(AlertDialog)field.get(a);assertTrue(dialog.isShowing());
                    assertEquals(1,new org.json.JSONArray(app.model.engine.callAttr("history_json").toString()).length());
                    dialog.getButton(AlertDialog.BUTTON_NEGATIVE).performClick();
                    assertEquals(1,new org.json.JSONArray(app.model.engine.callAttr("history_json").toString()).length());
                    clear.performClick();((AlertDialog)field.get(a)).getButton(AlertDialog.BUTTON_POSITIVE).performClick();
                }catch(Exception e){throw new RuntimeException(e);}
            });
            long end=System.currentTimeMillis()+5000;
            while(!app.model.engine.callAttr("history_json").toString().equals("[]") && System.currentTimeMillis()<end)Thread.sleep(100);
            assertEquals("[]",app.model.engine.callAttr("history_json").toString());Thread.sleep(900);
            screen.onActivity(a -> {assertNotNull(find(a.getWindow().getDecorView(),"Nenhum download no histórico."));assertFalse(find(a.getWindow().getDecorView(),"limpar_historico").isEnabled());});
            screen.recreate();Thread.sleep(900);
            assertEquals("[]",app.model.engine.callAttr("history_json").toString());
        }
        builtins.callAttr("exec","assert file_hashes()==before\nassert engine.recovery.path.read_bytes()==pending\nassert json.loads(engine.history_path.read_text())==[]\n",globals);
    }
}
