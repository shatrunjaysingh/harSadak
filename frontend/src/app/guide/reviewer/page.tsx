"use client";

import { GuidePage, Note, Part, Step, UI } from "../parts";

export default function ReviewerGuide() {
  return (
    <GuidePage who="समीक्षा अधिकारी / Reviewing officer" hi="मामलों की समीक्षा और निर्णय" en="Reviewing and deciding cases">
      <Note
        hi={<>कैमरा उल्लंघन ढूँढता है और साक्ष्य के साथ मामला तैयार करता है। निर्णय आपका है: आपकी स्वीकृति के बिना कोई चालान जारी नहीं होता।</>}
        en={<>The camera finds the violation and prepares the case with its evidence. You decide: no challan is issued without your approval.</>}
      />

      <Part id="sign-in" hi="1. साइन इन" en="1. Sign in">
        <Step n={1} hi={<>अपना <UI hi="यूज़रनेम" en="Username" /> और <UI hi="पासवर्ड" en="Password" /> डालें, फिर <UI hi="साइन इन" en="Sign in" />। खाते विभाग बनाता है; आप केवल अपने क्षेत्र के मामले देखेंगे।</>}
          en={<>Type your username and password, then Sign in. Accounts are made by your department; you see cases from your own area only.</>} />
        <Step n={2} hi={<>यदि राज्य ने दो-चरणीय साइन-इन चालू किया है (शुरू में बंद रहता है), तो फ़ोन के authenticator ऐप का 6 अंकों का कोड <UI hi="ऐप का कोड" en="Code from the app" /> में डालें। फ़ोन खो जाए तो रिकवरी कोड डालें या प्रशासक से रीसेट कराएँ।</>}
          en={<>If the state has turned on two-step sign-in (it is off at first), type the 6-digit code from your phone&apos;s authenticator app. Lost the phone? Use a recovery code, or ask your administrator to reset it.</>} />
        <Step n={3} hi={<>15 मिनट तक स्क्रीन न छूने पर आप साइन आउट हो जाते हैं; एक मिनट पहले चेतावनी आती है: <UI hi="साइन इन रहें" en="Stay signed in" />।</>}
          en={<>After 15 minutes without use you are signed out; a warning comes a minute before, with Stay signed in.</>} />
      </Part>

      <Part id="open" hi="2. मामला खोलें" en="2. Open a case">
        <Step n={4} hi={<>बाएँ मेनू में <UI hi="कैमरा मामले" en="Camera cases" />। टैब <UI hi="समीक्षा बाकी" en="To review" /> में वे मामले हैं जो आपके निर्णय की प्रतीक्षा में हैं। मामले की संख्या पर क्लिक करें।</>}
          en={<>In the left menu, Camera cases. The To review tab holds cases waiting for you. Click a case number.</>} />
        <Step n={5} hi={<>हर फ़्रेम देखें। चेहरे पहले से धुँधले हैं। <UI hi="स्थान" en="Location" />, समय और कैमरे की जाँच पढ़ें: निश्चित स्थान के बिना मामला चालान नहीं बन सकता।</>}
          en={<>Look at every frame; faces are already blurred. Read the Location, time and camera checks: without a certain location a case cannot become a challan.</>} />
        <Step n={6} hi={<><UI hi="AI द्वितीय जाँच" en="AI second look" /> केवल सलाह है, गलत हो सकती है। फ़्रेम खुद देखें और खुद तय करें।</>}
          en={<>The AI second look is advice only and can be wrong. Look at the frames and decide yourself.</>} />
      </Part>

      <Part id="plate" hi="3. नंबर प्लेट" en="3. Number plate">
        <Step n={7} hi={<><UI hi="नंबर प्लेट" en="Number plate" /> में फ़्रेम से पढ़कर प्लेट खुद टाइप करें और <UI hi="जाँचें" en="Check" /> दबाएँ। कैमरे की पढ़ी प्लेट तब तक छिपी रहती है जब तक वह कैमरा भरोसेमंद साबित न हो; आपके टाइप करने के बाद दिखती है कि वह मेल खाई या नहीं।</>}
          en={<>In Number plate, type the plate as you read it from the frame and press Check. The camera&apos;s own read stays hidden until that camera has proven itself; after you type, you see whether it matched yours.</>} />
        <Step n={8} hi={<><UI hi="वाहन रिकॉर्ड" en="Vehicle record" /> में पंजीकृत वाहन (प्रकार, रंग, मॉडल) देखें। फ़्रेम का वाहन इससे मेल न खाए तो अस्वीकृत करें। वाहन स्वामी का नाम, पता, मोबाइल आपको कभी नहीं दिखता: वे केवल स्वीकृत चालान पर छपते हैं।</>}
          en={<>In Vehicle record, see the registered vehicle (type, colour, model). If the vehicle in the frames does not match, reject. The owner&apos;s name, address and mobile are never shown to you: they are printed only on the approved challan.</>} />
      </Part>

      <Part id="decide" hi="4. निर्णय" en="4. Decide">
        <Step n={9} hi={<>स्वीकृति: बॉक्स पर टिक करें (&quot;मैंने हर फ़्रेम देखा है… वाहन मेल खाता है, उल्लंघन दिख रहा है&quot;), फिर <UI hi="स्वीकृत करें और चालान तैयार करें" en="Approve and prepare challan" />। राज्य की चेतावनी अवधि चल रही हो तो चालान की जगह चेतावनी जाती है।</>}
          en={<>To approve: tick the box (&quot;I have looked at every frame… the vehicle matches… the violation is visible&quot;), then Approve and prepare challan. During the state&apos;s warning period a warning goes instead of a fine.</>} />
        <Step n={10} hi={<>उल्लंघन न दिखे, प्लेट न पढ़ी जाए या वाहन मेल न खाए: <UI hi="कारण चुनें…" en="Choose a reason…" /> फिर <UI hi="अस्वीकृत करें" en="Reject" />। संदेह हो तो <UI hi="और साक्ष्य माँगें" en="Ask for more evidence" />। नोट में नाम, फ़ोन या पता न लिखें।</>}
          en={<>No violation, unreadable plate, or vehicle not matching: Choose a reason…, then Reject. Unsure: Ask for more evidence. Never write names, phone numbers or addresses in notes.</>} />
      </Part>

      <Part id="reports" hi="5. नागरिक रिपोर्ट और अपील" en="5. Citizen reports and appeals">
        <Step n={11} hi={<><UI hi="नागरिक रिपोर्ट" en="Citizen reports" />: प्लेट जाँचें, फिर <UI hi="वाहन स्वामी के लिए चेतावनी तैयार करें" en="Prepare a warning to the owner" />, या <UI hi="कार्रवाई योग्य नहीं, क्योंकि…" en="Not actionable because…" />। <UI hi="चालान के लिए भेजें" en="Send for a challan" /> केवल तब काम करता है जब राज्य ने इसे अधिसूचित किया हो; उस मामले का निर्णय कोई दूसरा अधिकारी करता है। रिपोर्ट करने वाले का नाम कभी नहीं बताया जाता।</>}
          en={<>Citizen reports: check the plate, then Prepare a warning to the owner, or Not actionable because…. Send for a challan works only where the state has notified it, and a different officer decides that case. The reporter is never named.</>} />
        <Step n={12} hi={<><UI hi="अपील" en="Appeals" />: जिस चालान को आपने स्वीकृत किया, उसकी अपील कोई दूसरा अधिकारी तय करता है। <UI hi="चालान बरकरार रखें" en="Uphold challan" /> या <UI hi="चालान रद्द करें" en="Cancel challan" />; आपका कारण वाहन स्वामी को बताया जाता है।</>}
          en={<>Appeals: an appeal against a challan you approved is decided by another officer. Uphold challan or Cancel challan; your reason is told to the owner.</>} />
      </Part>

      <Note
        hi={<>हर मामला खोलना, हर साक्ष्य फ़्रेम देखना और हर निर्णय आपके नाम और बैज के साथ ऑडिट लॉग में दर्ज होता है। मामला केवल ड्यूटी के काम से खोलें।</>}
        en={<>Every case you open, every evidence frame you view and every decision is recorded in the audit log with your name and badge. Open cases only for your work.</>}
      />
    </GuidePage>
  );
}
