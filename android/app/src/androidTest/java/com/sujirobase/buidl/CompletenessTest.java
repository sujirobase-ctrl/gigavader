package com.sujirobase.buidl;

import androidx.test.core.app.ApplicationProvider;
import androidx.test.ext.junit.runners.AndroidJUnit4;
import androidx.test.platform.app.InstrumentationRegistry;
import com.chaquo.python.PyObject;
import com.chaquo.python.Python;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.json.JSONObject;
import java.io.*;
import java.nio.charset.StandardCharsets;
import static org.junit.Assert.*;

@RunWith(AndroidJUnit4.class)
public class CompletenessTest {
    @Test public void nonExplicitCorpus() throws Exception {
        // Run only in a temporary Android user, never in the owner's profile.
        assertTrue("Dedicated Android user required",android.os.Process.myUid()>=1000000);
        BuidlApplication app=ApplicationProvider.getApplicationContext();
        long deadline=System.currentTimeMillis()+30000;
        while(app.model.engine==null && System.currentTimeMillis()<deadline)Thread.sleep(100);
        assertNotNull(app.model.engine);
        assertFalse(app.model.snapshot.optBoolean("busy"));
        assertFalse(app.model.snapshot.optBoolean("cookies"));
        String script;
        try(InputStream in=InstrumentationRegistry.getInstrumentation().getContext().getAssets().open("completeness_probe.py");
            ByteArrayOutputStream out=new ByteArrayOutputStream()){
            byte[] buffer=new byte[8192];int n;
            while((n=in.read(buffer))!=-1)out.write(buffer,0,n);
            script=out.toString("UTF-8");
        }
        PyObject globals=Python.getInstance().getModule("builtins").callAttr("dict");
        Python.getInstance().getModule("builtins").callAttr("exec",script,globals);
        String report=globals.callAttr("__getitem__","run_mobile").call(app.model.engine,"http://127.0.0.1:8877").toString();
        try(FileOutputStream out=new FileOutputStream(new File(app.getFilesDir(),"completeness-result.json"))){
            out.write(report.getBytes(StandardCharsets.UTF_8));
        }
        JSONObject result=new JSONObject(report);
        System.out.println("BUIDL COMPLETENESS "+result);
        assertTrue(result.optString("error"),result.optBoolean("passed"));
    }
}
