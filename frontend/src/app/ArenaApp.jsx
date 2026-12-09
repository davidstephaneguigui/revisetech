import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom';
import ArenaHeader from './ArenaHeader';
import StudentHub from '../features/accueil/StudentHub';
import StudentChallenges, { ChallengeQuiz } from '../features/defis/StudentChallenges';
import StudentNotebook from '../features/classeur/StudentNotebook';
import StudentProgram from '../features/programme/StudentProgram';
import SequenceDetail from '../features/classeur/SequenceDetail';
import ActivityPlayer from '../features/classeur/ActivityPlayer';
import StudentTools from '../features/outils/StudentTools';
import SimpleCalculator from '../features/outils/calculatrice/SimpleCalculator';
import ScientificCalculator from '../features/outils/calculatrice/ScientificCalculator';
import BaseConverter from '../features/outils/convertisseur/BaseConverter';
import ElectricityTools from '../features/outils/electricite/ElectricityTools';
import LogicTools from '../features/outils/logique/LogicTools';
import StudentProgression from '../features/progression/StudentProgression';


export default function ArenaApp() {
  const dataScript = document.getElementById('student-hub-data');
  const student = dataScript ? JSON.parse(dataScript.textContent) : {};

  return (
    <BrowserRouter basename="/eleve">
      {/* Le Header est là, visible sur toutes les pages */}
      <ArenaHeader student={student} />
      
      <Routes>
        <Route path="/" element={<StudentHub userData={student} />} />
        <Route path="/defis" element={<StudentChallenges />} />
        <Route path="/defis/quiz/:id" element={<ChallengeQuiz />} />
        <Route path="/classeur" element={<StudentNotebook />} />
        <Route path="/classeur/sequence/:sequenceId" element={<SequenceDetail />} />
        <Route path="/classeur/sequence/:sequenceId/activite/:activityId" element={<ActivityPlayer />} />
        <Route path="/outils" element={<StudentTools />} />
        <Route path="/outils/calculatrice" element={<SimpleCalculator />} />
        <Route path="/outils/calculatrice/scientifique" element={<ScientificCalculator />} />
        <Route path="/outils/convertisseur" element={<BaseConverter />} />
        <Route path="/outils/electricite" element={<ElectricityTools />} />
        <Route path="/outils/logique" element={<LogicTools />} />
        <Route path="/progression" element={<StudentProgression />} />
        <Route path="/programme" element={<StudentProgram />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </BrowserRouter>
  );
}