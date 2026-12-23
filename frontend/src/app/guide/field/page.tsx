"use client";

import { GuidePage, Note, Part, Step, UI } from "../parts";

export default function FieldGuide() {
  return (
    <GuidePage who="गश्ती दल / बॉडी कैमरा स्टाफ़ · Patrol crew / body-camera staff" hi="ड्यूटी पर: फ़ोन की स्क्रीन" en="On duty: the phone screen">
      <Note
        hi={<>आपका काम: वाहन या बॉडी कैमरे के साथ ड्यूटी शुरू करना, फ़ोन चालू रखना, और जो उल्लंघन दिखे उसे चिह्नित करना। आप कोई मामला, नंबर प्लेट या वाहन स्वामी की जानकारी नहीं देखते, और कोई चालान तय नहीं करते।</>}
        en={<>Your job: start duty with a vehicle or a body camera, keep the phone running, and mark violations you see. You see no cases, plates or owner details, and you decide no challans.</>}
      />

      <Part id="start" hi="1. ड्यूटी शुरू करें" en="1. Start the shift">
        <Step n={1} hi={<>अपने यूज़रनेम और पासवर्ड से साइन इन करें। <UI hi="ड्यूटी पर" en="On duty" /> स्क्रीन अपने आप खुलती है।</>}
          en={<>Sign in with your username and password. The On duty screen opens by itself.</>} />
        <Step n={2} hi={<><UI hi="गश्ती वाहन" en="Patrol vehicle" /> चुनें, या पैदल हों तो <UI hi="पैदल, बॉडी कैमरा" en="On foot, body camera" /> चुनकर <UI hi="बॉडी कैमरा नंबर" en="Body camera number" /> डालें।</>}
          en={<>Choose the Patrol vehicle, or, on foot, choose On foot, body camera and type the Body camera number.</>} />
        <Step n={3} hi={<><UI hi="ड्यूटी शुरू करें" en="Go on duty" /> दबाएँ। फ़ोन पूछे तो लोकेशन की अनुमति दें। फ़ोन को चार्जिंग पर लगाएँ और पूरी शिफ़्ट यह स्क्रीन खुली रखें।</>}
          en={<>Press Go on duty. Allow location when the phone asks. Plug the phone in and keep this screen open for the whole shift.</>} />
      </Part>

      <Part id="during" hi="2. शिफ़्ट के दौरान" en="2. During the shift">
        <Step n={4} hi={<><UI hi="आज की तैनाती" en="Today's posting" /> बताती है कि आज कहाँ जाना है। यह गोपनीय है: अपनी तैनाती किसी को न बताएँ।</>}
          en={<>Today&apos;s posting says where to go today. It is confidential: do not share where you are posted.</>} />
        <Step n={5} hi={<>फ़ोन को डैशबोर्ड पर रखें जहाँ से आसमान दिखे। <UI hi="GPS अच्छा" en="GPS good" /> दिखना चाहिए; <UI hi="GPS कमज़ोर" en="GPS weak" /> हो तो फ़ोन की जगह बदलें। कैमरे के साक्ष्य के लिए वाहन की स्थिति 30 मीटर के भीतर चाहिए।</>}
          en={<>Keep the phone on the dashboard where it sees the sky. It should show GPS good; if GPS weak, move the phone. The cameras&apos; evidence needs the vehicle&apos;s position within 30 m.</>} />
        <Step n={6} hi={<>उल्लंघन दिखे तो <UI hi="मुझे उल्लंघन दिख रहा है" en="I see a violation" /> के नीचे सही बटन दबाएँ (हेलमेट नहीं, तीन सवारी, गलत दिशा…)। वाहन न रोकें। निशान कभी जुर्माना नहीं होता: इससे पता चलता है कि कैमरे क्या चूक गए।</>}
          en={<>When you see a violation, tap the right button under I see a violation (No helmet, Triple riding, Wrong side…). Do not stop the vehicle. A mark is never a fine: it shows what the cameras missed.</>} />
        <Step n={7} hi={<>नेटवर्क न हो तो भी चिंता न करें: स्थिति और निशान फ़ोन में रुके रहते हैं और नेटवर्क आने पर भेजे जाते हैं। फ़ोन वाहन में छोड़ दें तो ठीक है; यह स्क्रीन खाली छोड़ने पर साइन आउट नहीं होती।</>}
          en={<>No network? Positions and marks wait on the phone and go when the network is back. Leaving the phone in the vehicle is fine; this screen does not sign out for being left alone.</>} />
      </Part>

      <Part id="end" hi="3. शिफ़्ट समाप्त करें" en="3. End the shift">
        <Step n={8} hi={<>ड्यूटी खत्म होने पर <UI hi="शिफ़्ट समाप्त करें" en="End shift" /> दबाएँ। लोकेशन केवल शिफ़्ट के दौरान भेजी जाती है, उसके बाद नहीं, और 30 दिन बाद हटा दी जाती है।</>}
          en={<>When duty ends, press End shift. Location is sent only during a shift, never after it, and removed after 30 days.</>} />
      </Part>

      <Note
        hi={<>फ़ोन, कैमरा या GPS काम न करे: अपने पर्यवेक्षक या कंट्रोल रूम को बताएँ। कंट्रोल रूम: ______________________</>}
        en={<>Phone, camera or GPS not working: tell your supervisor or the control room. Control room: ______________________</>}
      />
    </GuidePage>
  );
}
